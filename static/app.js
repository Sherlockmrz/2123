const state = {
  mode: "login",
  user: null,
  profile: null,
  conversations: [],
  activeConversationId: null,
  messages: [],
  sending: false,
};

const $ = (selector) => document.querySelector(selector);

const els = {
  authView: $("#authView"),
  chatView: $("#chatView"),
  loginTab: $("#loginTab"),
  registerTab: $("#registerTab"),
  authForm: $("#authForm"),
  authSubmit: $("#authSubmit"),
  authError: $("#authError"),
  emailInput: $("#emailInput"),
  passwordInput: $("#passwordInput"),
  userEmail: $("#userEmail"),
  logoutButton: $("#logoutButton"),
  newConversationButton: $("#newConversationButton"),
  conversationList: $("#conversationList"),
  conversationTitle: $("#conversationTitle"),
  messageList: $("#messageList"),
  messageForm: $("#messageForm"),
  messageInput: $("#messageInput"),
  sendButton: $("#sendButton"),
  chatError: $("#chatError"),
  profileButton: $("#profileButton"),
  profileDialog: $("#profileDialog"),
  closeProfileButton: $("#closeProfileButton"),
  profileSummary: $("#profileSummary"),
  profileJson: $("#profileJson"),
};

async function api(path, options = {}) {
  const response = await fetch(path, {
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
    ...options,
  });

  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.error || `请求失败: ${response.status}`);
  }
  return data;
}

function setAuthMode(mode) {
  state.mode = mode;
  els.loginTab.classList.toggle("active", mode === "login");
  els.registerTab.classList.toggle("active", mode === "register");
  els.authSubmit.textContent = mode === "login" ? "登录" : "注册并进入";
  els.authError.textContent = "";
}

function showAuth() {
  els.authView.classList.remove("hidden");
  els.chatView.classList.add("hidden");
}

function showChat() {
  els.authView.classList.add("hidden");
  els.chatView.classList.remove("hidden");
}

function formatTime(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function renderConversations() {
  els.conversationList.innerHTML = "";

  if (!state.conversations.length) {
    const empty = document.createElement("div");
    empty.className = "conversation-item";
    empty.innerHTML = "<strong>暂无历史</strong><span>点击新建会话开始</span>";
    els.conversationList.appendChild(empty);
    return;
  }

  state.conversations.forEach((conversation) => {
    const button = document.createElement("button");
    button.className = "conversation-item";
    button.type = "button";
    button.classList.toggle("active", conversation.id === state.activeConversationId);
    button.innerHTML = `
      <strong>${escapeHtml(conversation.title)}</strong>
      <span>${formatTime(conversation.updated_at)}</span>
    `;
    button.addEventListener("click", () => loadConversation(conversation.id));
    els.conversationList.appendChild(button);
  });
}

function escapeHtml(text) {
  return String(text)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function renderMessages() {
  els.messageList.innerHTML = "";

  if (!state.messages.length && !state.sending) {
    els.messageList.innerHTML = `
      <div class="empty-state">
        <h3>开始一次 ChatGPT 对话</h3>
        <p>试试输入: 我是一名后端开发，喜欢简洁回答。我正在做 AI 问答网站，请帮我设计接口。</p>
      </div>
    `;
    return;
  }

  state.messages.forEach((message) => {
    const node = document.createElement("article");
    node.className = `message ${message.role}`;
    node.innerHTML = `
      <span class="message-label">${message.role === "user" ? "你" : "ChatGPT"}</span>
      <div class="bubble">${escapeHtml(message.content)}</div>
    `;
    els.messageList.appendChild(node);
  });

  if (state.sending) {
    const typing = document.createElement("article");
    typing.className = "message assistant";
    typing.innerHTML = `
      <span class="message-label">ChatGPT</span>
      <div class="bubble typing">正在思考</div>
    `;
    els.messageList.appendChild(typing);
  }

  els.messageList.scrollTop = els.messageList.scrollHeight;
}

function renderProfile() {
  const profile = state.profile || { data: {}, summary: "暂无画像信息。" };
  els.profileSummary.textContent = profile.summary || "暂无画像信息。";
  els.profileJson.textContent = JSON.stringify(profile.data || {}, null, 2);
}

function renderApp() {
  if (!state.user) {
    showAuth();
    return;
  }

  showChat();
  els.userEmail.textContent = state.user.email;
  const active = state.conversations.find((item) => item.id === state.activeConversationId);
  els.conversationTitle.textContent = active?.title || "新的对话";
  els.sendButton.disabled = state.sending;
  els.messageInput.disabled = state.sending;
  renderConversations();
  renderMessages();
  renderProfile();
}

async function loadBootstrap() {
  const data = await api("/api/me");
  state.user = data.user;
  state.profile = data.profile;

  if (!state.user) {
    renderApp();
    return;
  }

  await loadConversations();
  if (state.conversations[0]) {
    await loadConversation(state.conversations[0].id);
  } else {
    await createConversation();
  }
}

async function loadConversations() {
  const data = await api("/api/conversations");
  state.conversations = data.conversations || [];
}

async function createConversation() {
  const data = await api("/api/conversations", { method: "POST", body: "{}" });
  state.activeConversationId = data.conversation.id;
  state.messages = [];
  await loadConversations();
  renderApp();
}

async function loadConversation(id) {
  state.activeConversationId = id;
  els.chatError.textContent = "";
  const data = await api(`/api/conversations/${id}`);
  state.messages = data.messages || [];
  renderApp();
}

async function submitAuth(event) {
  event.preventDefault();
  els.authError.textContent = "";
  els.authSubmit.disabled = true;

  try {
    const path = state.mode === "login" ? "/api/auth/login" : "/api/auth/register";
    const data = await api(path, {
      method: "POST",
      body: JSON.stringify({
        email: els.emailInput.value,
        password: els.passwordInput.value,
      }),
    });
    state.user = data.user;
    state.profile = data.profile;
    await loadConversations();
    if (state.conversations[0]) {
      await loadConversation(state.conversations[0].id);
    } else {
      await createConversation();
    }
  } catch (error) {
    els.authError.textContent = error.message;
  } finally {
    els.authSubmit.disabled = false;
    renderApp();
  }
}

async function logout() {
  await api("/api/auth/logout", { method: "POST", body: "{}" });
  state.user = null;
  state.profile = null;
  state.conversations = [];
  state.activeConversationId = null;
  state.messages = [];
  renderApp();
}

async function sendMessage(event) {
  event.preventDefault();
  const content = els.messageInput.value.trim();
  if (!content || state.sending) return;

  els.chatError.textContent = "";
  if (!state.activeConversationId) {
    await createConversation();
  }

  state.messages.push({
    role: "user",
    content,
    created_at: new Date().toISOString(),
  });
  state.sending = true;
  els.messageInput.value = "";
  resizeComposer();
  renderApp();

  try {
    const data = await api(`/api/conversations/${state.activeConversationId}/messages`, {
      method: "POST",
      body: JSON.stringify({ content }),
    });
    state.messages = data.messages || [];
    state.profile = data.profile || state.profile;
    await loadConversations();
  } catch (error) {
    els.chatError.textContent = error.message;
    const data = await api(`/api/conversations/${state.activeConversationId}`);
    state.messages = data.messages || state.messages;
  } finally {
    state.sending = false;
    renderApp();
  }
}

function resizeComposer() {
  els.messageInput.style.height = "auto";
  els.messageInput.style.height = `${Math.min(160, els.messageInput.scrollHeight)}px`;
}

els.loginTab.addEventListener("click", () => setAuthMode("login"));
els.registerTab.addEventListener("click", () => setAuthMode("register"));
els.authForm.addEventListener("submit", submitAuth);
els.logoutButton.addEventListener("click", logout);
els.newConversationButton.addEventListener("click", createConversation);
els.messageForm.addEventListener("submit", sendMessage);
els.profileButton.addEventListener("click", () => {
  renderProfile();
  els.profileDialog.showModal();
});
els.closeProfileButton.addEventListener("click", () => els.profileDialog.close());
els.messageInput.addEventListener("input", resizeComposer);
els.messageInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    els.messageForm.requestSubmit();
  }
});

setAuthMode("login");
loadBootstrap().catch((error) => {
  els.authError.textContent = error.message;
  renderApp();
});
