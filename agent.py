import json
import time
import re
import traceback
from openai import OpenAI
from config import LLM_BASE_URL, LLM_API_KEY, LLM_MODEL, LLM_MAX_TOKENS, LLM_TEMPERATURE, AGENT_SYSTEM_PROMPT
from tools import execute_tool, get_tools_schema, TOOLS
import database as db


client = OpenAI(base_url=LLM_BASE_URL, api_key=LLM_API_KEY)


def _extract_tool_call(text):
    """Extract tool call from LLM response text (handles both JSON tool blocks and XML-style)."""
    # Try ```tool blocks first
    pattern = r'```tool\s*\n?(.*?)\n?```'
    match = re.search(pattern, text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(1).strip())
        except json.JSONDecodeError:
            pass

    # Try JSON object with "name" key
    pattern2 = r'\{[^{}]*"name"\s*:\s*"[^"]+?"[^{}]*"args"\s*:\s*\{[^{}]*\}[^{}]*\}'
    match2 = re.search(pattern2, text, re.DOTALL)
    if match2:
        try:
            return json.loads(match2.group(0))
        except json.JSONDecodeError:
            pass

    return None


def _build_messages(conversation_id, user_message):
    """Build message list for LLM from conversation history."""
    messages = [{"role": "system", "content": AGENT_SYSTEM_PROMPT}]

    history = db.get_messages(conversation_id, limit=30)
    for msg in history:
        if msg["role"] == "user":
            messages.append({"role": "user", "content": msg["content"]})
        elif msg["role"] == "assistant":
            content = msg["content"]
            if msg.get("tool_call"):
                tool_json = json.dumps(msg["tool_call"])
                content += f"\n```tool\n{tool_json}\n```"
            messages.append({"role": "assistant", "content": content})
        elif msg["role"] == "tool":
            messages.append({"role": "user", "content": f"[Tool Result]\n{msg['content']}"})

    messages.append({"role": "user", "content": user_message})
    return messages


def chat(user_message: str, conversation_id: str, stream: bool = False):
    """Main agent chat function with tool execution loop."""
    # Save user message
    db.add_message(conversation_id, "user", user_message)

    # Build messages
    messages = _build_messages(conversation_id, user_message)

    max_iterations = 5
    iteration = 0
    full_response = ""
    tool_calls_made = []

    while iteration < max_iterations:
        iteration += 1
        start_time = time.time()

        try:
            # Try with function calling first
            tools_schema = get_tools_schema()
            response = client.chat.completions.create(
                model=LLM_MODEL,
                messages=messages,
                tools=tools_schema,
                tool_choice="auto",
                max_tokens=LLM_MAX_TOKENS,
                temperature=LLM_TEMPERATURE,
                stream=False
            )

            choice = response.choices[0]
            message = choice.message

            # Extract reasoning_content early (mimo-v2.5-pro thinking mode)
            reasoning = getattr(message, 'reasoning_content', None) or getattr(message, 'reasoning', None)

            # Check if model wants to call a tool via function calling
            if message.tool_calls:
                for tc in message.tool_calls:
                    tool_name = tc.function.name
                    try:
                        tool_args = json.loads(tc.function.arguments)
                    except json.JSONDecodeError:
                        tool_args = {}

                    # Execute tool
                    tool_start = time.time()
                    tool_result = execute_tool(tool_name, tool_args)
                    tool_duration = int((time.time() - tool_start) * 1000)

                    tool_calls_made.append({
                        "name": tool_name,
                        "args": tool_args,
                        "result": tool_result,
                        "duration_ms": tool_duration
                    })

                    # Log tool call
                    db.add_tool_log(conversation_id, None, tool_name, tool_args, tool_result, tool_duration,
                                    "success" if tool_result.get("status") == "success" else "error")

                    # Add assistant message with tool call (preserve reasoning_content for mimo-v2.5-pro thinking mode)
                    assistant_msg = {
                        "role": "assistant",
                        "content": message.content or "",
                        "tool_calls": [{
                            "id": tc.id,
                            "type": "function",
                            "function": {"name": tool_name, "arguments": json.dumps(tool_args)}
                        }]
                    }
                    if reasoning:
                        assistant_msg["reasoning_content"] = reasoning
                    messages.append(assistant_msg)

                    # Add tool result
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": json.dumps(tool_result, ensure_ascii=False)[:5000]
                    })

                continue  # Let model process tool results

            # No tool calls — this is the final response
            full_response = message.content or ""

            # Fallback: check if response contains tool call in text
            tool_call = _extract_tool_call(full_response)
            if tool_call and iteration < max_iterations:
                tool_name = tool_call.get("name", "")
                tool_args = tool_call.get("args", {})

                if tool_name in TOOLS:
                    # Remove the tool block from response text
                    clean_text = re.sub(r'```tool\s*\n?.*?\n?```', '', full_response, flags=re.DOTALL).strip()

                    tool_start = time.time()
                    tool_result = execute_tool(tool_name, tool_args)
                    tool_duration = int((time.time() - tool_start) * 1000)

                    tool_calls_made.append({
                        "name": tool_name,
                        "args": tool_args,
                        "result": tool_result,
                        "duration_ms": tool_duration
                    })

                    db.add_tool_log(conversation_id, None, tool_name, tool_args, tool_result, tool_duration,
                                    "success" if tool_result.get("status") == "success" else "error")

                    messages.append({"role": "assistant", "content": clean_text or f"[Using tool: {tool_name}]", **({"reasoning_content": reasoning} if reasoning else {})})
                    messages.append({"role": "user", "content": f"[Tool Result for {tool_name}]\n{json.dumps(tool_result, ensure_ascii=False)[:5000]}"})
                    continue

            break  # No tool call, we're done

        except Exception as e:
            full_response = f"Error calling LLM: {str(e)}\n{traceback.format_exc()}"
            break

    # Save assistant response
    tool_call_summary = tool_calls_made[-1] if tool_calls_made else None
    msg_id = db.add_message(
        conversation_id, "assistant", full_response,
        tool_call=tool_call_summary
    )

    # Log tool calls
    for tc in tool_calls_made:
        db.add_tool_log(conversation_id, msg_id, tc["name"], tc["args"], tc["result"], tc["duration_ms"])

    # Update conversation title if first exchange
    messages_count = len(db.get_messages(conversation_id))
    if messages_count <= 2:
        title = user_message[:60] + ("..." if len(user_message) > 60 else "")
        db.update_conversation(conversation_id, title=title)

    return {
        "response": full_response,
        "tool_calls": tool_calls_made,
        "conversation_id": conversation_id,
        "message_id": msg_id,
        "iterations": iteration
    }


async def chat_stream(user_message: str, conversation_id: str):
    """Streaming version of chat — yields SSE events."""
    import asyncio
    import json as json_mod

    db.add_message(conversation_id, "user", user_message)
    messages = _build_messages(conversation_id, user_message)

    max_iterations = 5
    iteration = 0
    full_response = ""
    tool_calls_made = []

    while iteration < max_iterations:
        iteration += 1

        try:
            tools_schema = get_tools_schema()
            response = client.chat.completions.create(
                model=LLM_MODEL,
                messages=messages,
                tools=tools_schema,
                tool_choice="auto",
                max_tokens=LLM_MAX_TOKENS,
                temperature=LLM_TEMPERATURE,
                stream=True
            )

            collected_content = ""
            collected_reasoning = ""
            tool_calls_data = {}

            for chunk in response:
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta

                if delta.content:
                    collected_content += delta.content
                    yield f"data: {json_mod.dumps({'type': 'token', 'content': delta.content})}\n\n"

                # Capture reasoning_content from mimo-v2.5-pro thinking mode
                rc = getattr(delta, 'reasoning_content', None) or getattr(delta, 'reasoning', None)
                if rc:
                    collected_reasoning += rc

                if delta.tool_calls:
                    for tc in delta.tool_calls:
                        idx = tc.index
                        if idx not in tool_calls_data:
                            tool_calls_data[idx] = {"id": tc.id or "", "name": "", "arguments": ""}
                        if tc.function:
                            if tc.function.name:
                                tool_calls_data[idx]["name"] = tc.function.name
                            if tc.function.arguments:
                                tool_calls_data[idx]["arguments"] += tc.function.arguments

            # Process tool calls if any
            if tool_calls_data:
                for idx, tc_data in tool_calls_data.items():
                    tool_name = tc_data["name"]
                    try:
                        tool_args = json_mod.loads(tc_data["arguments"])
                    except:
                        tool_args = {}

                    yield f"data: {json_mod.dumps({'type': 'tool_start', 'name': tool_name, 'args': tool_args})}\n\n"

                    tool_start = time.time()
                    tool_result = execute_tool(tool_name, tool_args)
                    tool_duration = int((time.time() - tool_start) * 1000)

                    tool_calls_made.append({
                        "name": tool_name,
                        "args": tool_args,
                        "result": tool_result,
                        "duration_ms": tool_duration
                    })

                    db.add_tool_log(conversation_id, None, tool_name, tool_args, tool_result, tool_duration,
                                    "success" if tool_result.get("status") == "success" else "error")

                    yield f"data: {json_mod.dumps({'type': 'tool_result', 'name': tool_name, 'result': tool_result, 'duration_ms': tool_duration})}\n\n"

                    assistant_msg = {
                        "role": "assistant",
                        "content": collected_content or "",
                        "tool_calls": [{
                            "id": tc_data["id"],
                            "type": "function",
                            "function": {"name": tool_name, "arguments": tc_data["arguments"]}
                        }]
                    }
                    if collected_reasoning:
                        assistant_msg["reasoning_content"] = collected_reasoning
                    messages.append(assistant_msg)
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tc_data["id"],
                        "content": json_mod.dumps(tool_result, ensure_ascii=False)[:5000]
                    })

                continue

            # Check text-based tool calls (fallback)
            tool_call = _extract_tool_call(collected_content)
            if tool_call and iteration < max_iterations:
                tool_name = tool_call.get("name", "")
                tool_args = tool_call.get("args", {})
                if tool_name in TOOLS:
                    yield f"data: {json_mod.dumps({'type': 'tool_start', 'name': tool_name, 'args': tool_args})}\n\n"

                    tool_start = time.time()
                    tool_result = execute_tool(tool_name, tool_args)
                    tool_duration = int((time.time() - tool_start) * 1000)

                    tool_calls_made.append({"name": tool_name, "args": tool_args, "result": tool_result, "duration_ms": tool_duration})

                    yield f"data: {json_mod.dumps({'type': 'tool_result', 'name': tool_name, 'result': tool_result, 'duration_ms': tool_duration})}\n\n"

                    clean_text = re.sub(r'```tool\s*\n?.*?\n?```', '', collected_content, flags=re.DOTALL).strip()
                    fallback_msg = {"role": "assistant", "content": clean_text or f"[Using tool: {tool_name}]"}
                    if collected_reasoning:
                        fallback_msg["reasoning_content"] = collected_reasoning
                    messages.append(fallback_msg)
                    messages.append({"role": "user", "content": f"[Tool Result for {tool_name}]\n{json_mod.dumps(tool_result, ensure_ascii=False)[:5000]}"})
                    full_response = collected_content
                    continue

            full_response = collected_content
            break

        except Exception as e:
            error_msg = f"Error: {str(e)}"
            yield f"data: {json_mod.dumps({'type': 'error', 'content': error_msg})}\n\n"
            full_response = error_msg
            break

    # Save final response
    tool_call_summary = tool_calls_made[-1] if tool_calls_made else None
    msg_id = db.add_message(conversation_id, "assistant", full_response, tool_call=tool_call_summary)

    messages_count = len(db.get_messages(conversation_id))
    if messages_count <= 2:
        title = user_message[:60] + ("..." if len(user_message) > 60 else "")
        db.update_conversation(conversation_id, title=title)

    yield f"data: {json_mod.dumps({'type': 'done', 'message_id': msg_id, 'tool_calls': len(tool_calls_made)})}\n\n"
