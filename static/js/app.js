// ===== State =====
let currentConversationId = null;
let currentView = 'chat';
let isStreaming = true;
let isProcessing = false;

// ===== Init =====
document.addEventListener('DOMContentLoaded', () => {
    loadConversations();
    refreshSystem();
});

// ===== Sidebar =====
function toggleSidebar() {
    const sidebar = document.getElementById('sidebar');
    sidebar.classList.toggle('collapsed');
    sidebar.classList.toggle('open');
}

// ===== Views =====
function switchView(view) {
    currentView = view;
    document.querySelectorAll('.view').forEach(v => v.classList.remove('active'));
    document.getElementById(`view-${view}`).classList.add('active');
    document.querySelectorAll('.nav-item').forEach(n => n.classList.remove('active'));
    document.querySelector(`.nav-item[data-view="${view}"]`).classList.add('active');

    if (view === 'tasks') loadTasks();
    if (view === 'tools') loadToolLogs();
    if (view === 'system') refreshSystem();
    if (view === 'files') loadFiles();
}

// ===== Conversations =====
async function loadConversations() {
    try {
        const res = await fetch('/api/conversations');
        const data = await res.json();
        renderConversations(data);
    } catch (e) {
        console.error('Failed to load conversations:', e);
    }
}

function renderConversations(conversations) {
    const list = document.getElementById('conversationList');
    if (!conversations.length) {
        list.innerHTML = '<div style="padding:12px;color:var(--text-muted);font-size:12px;text-align:center">No conversations yet</div>';
        return;
    }
    list.innerHTML = conversations.map(c => `
        <div class="conv-item ${c.id === currentConversationId ? 'active' : ''}" onclick="loadConversation('${c.id}')">
            <span class="conv-item-title">${escapeHtml(c.title)}</span>
            <button class="conv-item-delete" onclick="event.stopPropagation();deleteConversation('${c.id}')" title="Delete">
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M18 6L6 18M6 6l12 12"/></svg>
            </button>
        </div>
    `).join('');
}

async function loadConversation(cid) {
    currentConversationId = cid;
    try {
        const res = await fetch(`/api/conversations/${cid}`);
        const data = await res.json();

        document.getElementById('chatTitle').textContent = data.conversation.title;
        document.getElementById('welcomeScreen').style.display = 'none';

        const container = document.getElementById('chatMessages');
        container.innerHTML = '';

        for (const msg of data.messages) {
            appendMessage(msg.role, msg.content, msg.tool_call);
        }

        loadConversations();
        switchView('chat');
        scrollToBottom();
    } catch (e) {
        console.error('Failed to load conversation:', e);
    }
}

async function deleteConversation(cid) {
    if (!confirm('Delete this conversation?')) return;
    await fetch(`/api/conversations/${cid}`, { method: 'DELETE' });
    if (cid === currentConversationId) {
        currentConversationId = null;
        newChat();
    }
    loadConversations();
}

function newChat() {
    currentConversationId = null;
    document.getElementById('chatMessages').innerHTML = '';
    document.getElementById('welcomeScreen').style.display = 'flex';
    document.getElementById('chatTitle').textContent = 'New Chat';
    document.getElementById('chatMessages').appendChild(document.getElementById('welcomeScreen'));
    switchView('chat');
}

// ===== Chat =====
function handleKeyDown(e) {
    if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        sendMessage();
    }
}

function autoResize(el) {
    el.style.height = 'auto';
    el.style.height = Math.min(el.scrollHeight, 200) + 'px';
}

function useSuggestion(text) {
    document.getElementById('chatInput').value = text;
    sendMessage();
}

function toggleStreamMode() {
    isStreaming = !isStreaming;
    const btn = document.getElementById('streamToggle');
    btn.style.opacity = isStreaming ? '1' : '0.5';
    btn.title = isStreaming ? 'Streaming: ON' : 'Streaming: OFF';
}

async function sendMessage() {
    const input = document.getElementById('chatInput');
    const message = input.value.trim();
    if (!message || isProcessing) return;

    isProcessing = true;
    input.value = '';
    input.style.height = 'auto';

    document.getElementById('welcomeScreen').style.display = 'none';
    document.getElementById('sendBtn').disabled = true;

    appendMessage('user', message);

    if (isStreaming) {
        await sendStreaming(message);
    } else {
        await sendNormal(message);
    }

    isProcessing = false;
    document.getElementById('sendBtn').disabled = false;
    loadConversations();
}

async function sendNormal(message) {
    const assistantMsg = appendMessage('assistant', '', null, true);

    try {
        const res = await fetch('/api/chat', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ message, conversation_id: currentConversationId })
        });
        const data = await res.json();

        currentConversationId = data.conversation_id;
        document.getElementById('chatTitle').textContent = message.slice(0, 60);

        // Update the assistant message
        const contentEl = assistantMsg.querySelector('.message-text');
        contentEl.innerHTML = formatContent(data.response);

        // Show tool calls
        if (data.tool_calls && data.tool_calls.length) {
            for (const tc of data.tool_calls) {
                appendToolBlock(assistantMsg, tc);
            }
        }

        removeTypingIndicator(assistantMsg);
    } catch (e) {
        const contentEl = assistantMsg.querySelector('.message-text');
        contentEl.innerHTML = `<span style="color:var(--error)">Error: ${escapeHtml(e.message)}</span>`;
        removeTypingIndicator(assistantMsg);
    }
}

async function sendStreaming(message) {
    const assistantMsg = appendMessage('assistant', '', null, true);
    const contentEl = assistantMsg.querySelector('.message-text');
    let fullContent = '';

    try {
        const res = await fetch('/api/chat/stream', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ message, conversation_id: currentConversationId })
        });

        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';

        while (true) {
            const { done, value } = await reader.read();
            if (done) break;

            buffer += decoder.decode(value, { stream: true });
            const lines = buffer.split('\n');
            buffer = lines.pop() || '';

            for (const line of lines) {
                if (!line.startsWith('data: ')) continue;
                try {
                    const event = JSON.parse(line.slice(6));

                    if (event.type === 'token') {
                        fullContent += event.content;
                        contentEl.innerHTML = formatContent(fullContent);
                        scrollToBottom();
                    } else if (event.type === 'tool_start') {
                        appendToolBlock(assistantMsg, { name: event.name, args: event.args, result: null, pending: true });
                    } else if (event.type === 'tool_result') {
                        updateToolBlock(assistantMsg, event.name, event.result, event.duration_ms);
                    } else if (event.type === 'error') {
                        contentEl.innerHTML += `<br><span style="color:var(--error)">${escapeHtml(event.content)}</span>`;
                    } else if (event.type === 'done') {
                        currentConversationId = currentConversationId; // already set
                    }
                } catch (parseErr) {
                    // skip non-JSON lines
                }
            }
        }

        removeTypingIndicator(assistantMsg);
        if (!fullContent.trim()) {
            contentEl.innerHTML = '<span style="color:var(--text-muted)">Done.</span>';
        }
    } catch (e) {
        contentEl.innerHTML = `<span style="color:var(--error)">Error: ${escapeHtml(e.message)}</span>`;
        removeTypingIndicator(assistantMsg);
    }
}

// ===== Message DOM =====
function appendMessage(role, content, toolCall = null, withTyping = false) {
    const container = document.getElementById('chatMessages');
    const div = document.createElement('div');
    div.className = `message ${role}`;

    const avatar = role === 'user' ? 'U' : 'M';
    let inner = `
        <div class="message-avatar">${avatar}</div>
        <div class="message-content">
            <div class="message-text">${role === 'user' ? escapeHtml(content) : formatContent(content)}</div>
    `;

    if (withTyping) {
        inner += `<div class="typing-indicator"><div class="typing-dot"></div><div class="typing-dot"></div><div class="typing-dot"></div></div>`;
    }

    inner += '</div>';
    div.innerHTML = inner;
    container.appendChild(div);
    scrollToBottom();
    return div;
}

function appendToolBlock(msgEl, toolCall) {
    const contentEl = msgEl.querySelector('.message-content');
    const block = document.createElement('div');
    block.className = 'tool-block';
    block.setAttribute('data-tool', toolCall.name);

    let resultHtml = '';
    if (toolCall.result) {
        const resultStr = typeof toolCall.result === 'string' ? toolCall.result : JSON.stringify(toolCall.result, null, 2);
        resultHtml = `<div class="tool-block-result">${escapeHtml(resultStr.slice(0, 2000))}</div>`;
    }

    block.innerHTML = `
        <div class="tool-block-header">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14.7 6.3a1 1 0 000 1.4l1.6 1.6a1 1 0 001.4 0l3.77-3.77a6 6 0 01-7.94 7.94l-6.91 6.91a2.12 2.12 0 01-3-3l6.91-6.91a6 6 0 017.94-7.94l-3.76 3.76z"/></svg>
            ${escapeHtml(toolCall.name)} ${toolCall.pending ? '<span style="color:var(--warning)">running...</span>' : `<span style="color:var(--text-muted)">${toolCall.duration_ms || 0}ms</span>`}
        </div>
        ${resultHtml}
    `;
    contentEl.appendChild(block);
    scrollToBottom();
}

function updateToolBlock(msgEl, toolName, result, durationMs) {
    const block = msgEl.querySelector(`.tool-block[data-tool="${toolName}"]`);
    if (!block) return;

    const header = block.querySelector('.tool-block-header');
    header.innerHTML = `
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14.7 6.3a1 1 0 000 1.4l1.6 1.6a1 1 0 001.4 0l3.77-3.77a6 6 0 01-7.94 7.94l-6.91 6.91a2.12 2.12 0 01-3-3l6.91-6.91a6 6 0 017.94-7.94l-3.76 3.76z"/></svg>
        ${escapeHtml(toolName)} <span style="color:var(--text-muted)">${durationMs}ms</span>
    `;

    const resultStr = typeof result === 'string' ? result : JSON.stringify(result, null, 2);
    let resultDiv = block.querySelector('.tool-block-result');
    if (!resultDiv) {
        resultDiv = document.createElement('div');
        resultDiv.className = 'tool-block-result';
        block.appendChild(resultDiv);
    }
    resultDiv.textContent = resultStr.slice(0, 2000);
    scrollToBottom();
}

function removeTypingIndicator(msgEl) {
    const typing = msgEl.querySelector('.typing-indicator');
    if (typing) typing.remove();
}

// ===== Tasks =====
let currentTaskFilter = null;

async function loadTasks() {
    try {
        const url = currentTaskFilter ? `/api/tasks?status=${currentTaskFilter}` : '/api/tasks';
        const res = await fetch(url);
        const data = await res.json();
        renderTasks(data);
    } catch (e) {
        console.error('Failed to load tasks:', e);
    }
}

function renderTasks(tasks) {
    const list = document.getElementById('taskList');
    if (!tasks.length) {
        list.innerHTML = '<div style="padding:40px;text-align:center;color:var(--text-muted)">No tasks found</div>';
        return;
    }
    list.innerHTML = tasks.map(t => `
        <div class="task-card">
            <div class="task-status-indicator ${t.status}"></div>
            <div class="task-info">
                <h4>${escapeHtml(t.title)}</h4>
                ${t.description ? `<p>${escapeHtml(t.description)}</p>` : ''}
                <div class="task-meta">
                    <span>${formatDate(t.created_at)}</span>
                    ${t.completed_at ? `<span>Completed: ${formatDate(t.completed_at)}</span>` : ''}
                </div>
            </div>
            <span class="task-priority ${t.priority}">${t.priority}</span>
        </div>
    `).join('');
}

function filterTasks(status, btn) {
    currentTaskFilter = status;
    document.querySelectorAll('.filter-btn').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    loadTasks();
}

function showTaskModal() {
    document.getElementById('taskModal').style.display = 'flex';
    document.getElementById('taskTitle').focus();
}

function hideTaskModal() {
    document.getElementById('taskModal').style.display = 'none';
    document.getElementById('taskTitle').value = '';
    document.getElementById('taskDesc').value = '';
    document.getElementById('taskPriority').value = 'normal';
}

async function createTask() {
    const title = document.getElementById('taskTitle').value.trim();
    if (!title) return;

    await fetch('/api/tasks', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            title,
            description: document.getElementById('taskDesc').value,
            priority: document.getElementById('taskPriority').value,
            conversation_id: currentConversationId
        })
    });

    hideTaskModal();
    loadTasks();
}

// ===== Tool Logs =====
async function loadToolLogs() {
    try {
        const res = await fetch('/api/tool-logs?limit=100');
        const data = await res.json();
        renderToolLogs(data);
    } catch (e) {
        console.error('Failed to load tool logs:', e);
    }
}

function renderToolLogs(logs) {
    const container = document.getElementById('toolLogs');
    if (!logs.length) {
        container.innerHTML = '<div style="padding:40px;text-align:center;color:var(--text-muted)">No tool calls yet</div>';
        return;
    }
    container.innerHTML = logs.map(l => `
        <div class="tool-log-item">
            <div class="tool-log-status ${l.status}"></div>
            <span class="tool-log-name">${escapeHtml(l.tool_name)}</span>
            <span class="tool-log-duration">${l.duration_ms || 0}ms</span>
            <span class="tool-log-time">${formatDate(l.created_at)}</span>
        </div>
    `).join('');
}

// ===== System =====
async function refreshSystem() {
    try {
        const res = await fetch('/api/system');
        const data = await res.json();
        renderSystem(data);
    } catch (e) {
        console.error('Failed to load system info:', e);
    }
}

function renderSystem(data) {
    const grid = document.getElementById('systemGrid');
    const s = data.system;
    const a = data.agent;
    const st = data.stats;

    function getLevel(pct) { return pct > 80 ? 'high' : pct > 50 ? 'medium' : 'low'; }

    grid.innerHTML = `
        <div class="system-card">
            <h3>CPU</h3>
            <div class="system-stat">${s.cpu_percent}%</div>
            <div class="progress-bar"><div class="progress-bar-fill ${getLevel(s.cpu_percent)}" style="width:${s.cpu_percent}%"></div></div>
        </div>
        <div class="system-card">
            <h3>Memory</h3>
            <div class="system-stat">${s.memory.percent}%</div>
            <div class="system-stat-label">${s.memory.used_mb}MB / ${s.memory.total_mb}MB</div>
            <div class="progress-bar"><div class="progress-bar-fill ${getLevel(s.memory.percent)}" style="width:${s.memory.percent}%"></div></div>
        </div>
        <div class="system-card">
            <h3>Disk</h3>
            <div class="system-stat">${s.disk.percent}%</div>
            <div class="system-stat-label">${s.disk.used_gb}GB / ${s.disk.total_gb}GB</div>
            <div class="progress-bar"><div class="progress-bar-fill ${getLevel(s.disk.percent)}" style="width:${s.disk.percent}%"></div></div>
        </div>
        <div class="system-card">
            <h3>Agent Model</h3>
            <div style="font-size:18px;font-weight:600;margin-bottom:8px">${a.model}</div>
            <div class="system-stat-label">${a.endpoint}</div>
        </div>
        <div class="system-card">
            <h3>Conversations</h3>
            <div class="system-stat">${st.total_conversations}</div>
            <div class="system-stat-label">${st.total_messages} total messages</div>
        </div>
        <div class="system-card">
            <h3>Tasks</h3>
            <div class="system-stat">${st.total_tasks}</div>
            <div class="system-stat-label">${st.tasks_pending} pending / ${st.tasks_completed} completed / ${st.tasks_failed} failed</div>
        </div>
        <div class="system-card">
            <h3>Tool Calls</h3>
            <div class="system-stat">${st.total_tool_calls}</div>
            <div class="system-stat-label">${st.tool_calls_success} success / ${st.tool_calls_error} errors</div>
        </div>
    `;
}

// ===== Files =====
let currentFilePath = '.';

async function loadFiles(path) {
    if (path !== undefined) currentFilePath = path;
    try {
        const res = await fetch(`/api/files?path=${encodeURIComponent(currentFilePath)}`);
        const data = await res.json();
        renderFiles(data);
    } catch (e) {
        console.error('Failed to load files:', e);
    }
}

function renderFiles(data) {
    const container = document.getElementById('fileList');
    document.getElementById('currentPath').textContent = data.path || currentFilePath;

    if (!data.entries || !data.entries.length) {
        container.innerHTML = '<div style="padding:40px;text-align:center;color:var(--text-muted)">Empty directory</div>';
        return;
    }

    let html = '';
    if (currentFilePath !== '.' && currentFilePath !== '/') {
        const parent = currentFilePath.split('/').slice(0, -1).join('/') || '.';
        html += `<div class="file-item" onclick="loadFiles('${escapeHtml(parent)}')">
            <span class="file-icon">..</span>
            <span class="file-name">Parent Directory</span>
        </div>`;
    }

    html += data.entries.map(f => {
        const icon = f.type === 'dir' ? '&#128193;' : '&#128196;';
        const size = f.size !== null ? formatBytes(f.size) : '';
        const nextPath = currentFilePath === '.' ? f.name : `${currentFilePath}/${f.name}`;
        const onclick = f.type === 'dir' ? `onclick="loadFiles('${escapeHtml(nextPath)}')"` : '';
        return `<div class="file-item" ${onclick}>
            <span class="file-icon">${icon}</span>
            <span class="file-name">${escapeHtml(f.name)}</span>
            <span class="file-size">${size}</span>
        </div>`;
    }).join('');

    container.innerHTML = html;
}

// ===== Utilities =====
function escapeHtml(text) {
    if (!text) return '';
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

function formatContent(text) {
    if (!text) return '';
    let html = escapeHtml(text);

    // Code blocks
    html = html.replace(/```(\w*)\n([\s\S]*?)```/g, (_, lang, code) => {
        return `<pre><code class="language-${lang}">${code}</code></pre>`;
    });

    // Inline code
    html = html.replace(/`([^`]+)`/g, '<code>$1</code>');

    // Bold
    html = html.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');

    // Italic
    html = html.replace(/\*(.+?)\*/g, '<em>$1</em>');

    // Line breaks
    html = html.replace(/\n/g, '<br>');

    return html;
}

function formatDate(iso) {
    if (!iso) return '';
    const d = new Date(iso + 'Z');
    return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
}

function formatBytes(bytes) {
    if (bytes === 0) return '0 B';
    const k = 1024;
    const sizes = ['B', 'KB', 'MB', 'GB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i];
}

function scrollToBottom() {
    const container = document.getElementById('chatMessages');
    container.scrollTop = container.scrollHeight;
}
