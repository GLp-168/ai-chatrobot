(() => {
  "use strict";

  const STORAGE_KEY = "ai-chatbot.conversations.v1";
  const MAX_CONVERSATIONS = 50;

  const elements = {
    body: document.body,
    sidebar: document.querySelector("#sidebar"),
    sidebarScrim: document.querySelector("#sidebar-scrim"),
    mobileMenuButton: document.querySelector("#mobile-menu-button"),
    newChatButton: document.querySelector("#new-chat-button"),
    conversationList: document.querySelector("#conversation-list"),
    conversationEmpty: document.querySelector("#conversation-empty"),
    conversationCount: document.querySelector("#conversation-count"),
    serviceStatus: document.querySelector("#service-status"),
    activeTitle: document.querySelector("#active-conversation-title"),
    activeStatus: document.querySelector("#active-conversation-status"),
    deleteButton: document.querySelector("#delete-button"),
    transcript: document.querySelector("#transcript"),
    emptyState: document.querySelector("#empty-state"),
    composer: document.querySelector("#composer"),
    messageInput: document.querySelector("#message-input"),
    characterCount: document.querySelector("#character-count"),
    sendButton: document.querySelector("#send-button"),
    stopButton: document.querySelector("#stop-button"),
    notice: document.querySelector("#notice"),
    deleteDialog: document.querySelector("#delete-dialog"),
  };

  const state = {
    currentConversationId: null,
    conversations: loadConversationIndex(),
    messages: [],
    isStreaming: false,
    abortController: null,
  };

  class StreamEventError extends Error {}

  function loadConversationIndex() {
    try {
      const stored = JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]");
      if (!Array.isArray(stored)) {
        return [];
      }
      return stored
        .filter((item) => (
          item
          && typeof item.id === "string"
          && isUuid(item.id)
          && typeof item.title === "string"
          && typeof item.updatedAt === "string"
        ))
        .slice(0, MAX_CONVERSATIONS);
    } catch {
      return [];
    }
  }

  function isUuid(value) {
    const uuidPattern = (
      /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i
    );
    return uuidPattern.test(value);
  }

  function saveConversationIndex() {
    try {
      localStorage.setItem(
        STORAGE_KEY,
        JSON.stringify(state.conversations.slice(0, MAX_CONVERSATIONS)),
      );
    } catch {
      setNotice("浏览器无法保存会话索引，聊天内容仍会保存在服务端");
    }
  }

  function upsertConversation(id, firstMessage) {
    const existing = state.conversations.find((item) => item.id === id);
    const title = existing?.title || createConversationTitle(firstMessage);
    state.conversations = [
      { id, title, updatedAt: new Date().toISOString() },
      ...state.conversations.filter((item) => item.id !== id),
    ].slice(0, MAX_CONVERSATIONS);
    saveConversationIndex();
    renderConversationList();
    updateWorkspaceHeader("已同步");
  }

  function removeConversationFromIndex(id) {
    state.conversations = state.conversations.filter((item) => item.id !== id);
    saveConversationIndex();
    renderConversationList();
  }

  function createConversationTitle(message) {
    const normalized = message.replace(/\s+/g, " ").trim();
    if (!normalized) {
      return "新对话";
    }
    return normalized.length > 28 ? `${normalized.slice(0, 28)}…` : normalized;
  }

  function renderConversationList() {
    elements.conversationList.replaceChildren();
    elements.conversationCount.textContent = String(state.conversations.length);
    elements.conversationEmpty.hidden = state.conversations.length > 0;

    for (const conversation of state.conversations) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "conversation-item";
      button.disabled = state.isStreaming;
      button.dataset.conversationId = conversation.id;
      if (conversation.id === state.currentConversationId) {
        button.setAttribute("aria-current", "page");
      }

      const title = document.createElement("strong");
      title.textContent = conversation.title;
      const updatedAt = document.createElement("span");
      updatedAt.textContent = formatConversationDate(conversation.updatedAt);
      button.append(title, updatedAt);
      button.addEventListener("click", () => selectConversation(conversation.id));
      elements.conversationList.append(button);
    }
  }

  function formatConversationDate(value) {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) {
      return "";
    }
    const today = new Date();
    if (date.toDateString() === today.toDateString()) {
      return new Intl.DateTimeFormat("zh-CN", {
        hour: "2-digit",
        minute: "2-digit",
      }).format(date);
    }
    return new Intl.DateTimeFormat("zh-CN", {
      month: "2-digit",
      day: "2-digit",
    }).format(date);
  }

  function renderTranscript() {
    elements.transcript.replaceChildren();
    if (state.messages.length === 0) {
      elements.transcript.append(elements.emptyState);
      return;
    }

    for (const message of state.messages) {
      elements.transcript.append(createMessageElement(message));
    }
    scrollTranscriptToBottom(false);
  }

  function createMessageElement(message) {
    const article = document.createElement("article");
    article.className = `message message--${message.role}`;
    article.dataset.state = message.state || "complete";

    const header = document.createElement("div");
    header.className = "message-header";
    const author = document.createElement("strong");
    author.textContent = message.role === "user" ? "你" : "AI ChatBot";
    header.append(author);

    const content = document.createElement("div");
    content.className = "message-content";
    content.textContent = message.content;

    const meta = document.createElement("div");
    meta.className = "message-meta";
    meta.textContent = message.meta || "";
    meta.hidden = !message.meta;

    article.append(header, content, meta);
    message.element = article;
    return article;
  }

  function updateMessageElement(message) {
    if (!message.element) {
      return;
    }
    message.element.dataset.state = message.state || "complete";
    message.element.querySelector(".message-content").textContent = message.content;
    const meta = message.element.querySelector(".message-meta");
    meta.textContent = message.meta || "";
    meta.hidden = !message.meta;
    scrollTranscriptToBottom(true);
  }

  function appendMessage(message) {
    if (state.messages.length === 0) {
      elements.transcript.replaceChildren();
    }
    state.messages.push(message);
    elements.transcript.append(createMessageElement(message));
    scrollTranscriptToBottom(true);
  }

  function scrollTranscriptToBottom(smooth) {
    requestAnimationFrame(() => {
      elements.transcript.scrollTo({
        top: elements.transcript.scrollHeight,
        behavior: smooth ? "smooth" : "auto",
      });
    });
  }

  function updateWorkspaceHeader(statusText = "准备就绪") {
    const current = state.conversations.find(
      (item) => item.id === state.currentConversationId,
    );
    elements.activeTitle.textContent = current?.title || "新对话";
    elements.activeStatus.textContent = statusText;
    elements.deleteButton.disabled = !state.currentConversationId || state.isStreaming;
  }

  function setStreaming(isStreaming) {
    state.isStreaming = isStreaming;
    elements.messageInput.disabled = isStreaming;
    elements.sendButton.hidden = isStreaming;
    elements.stopButton.hidden = !isStreaming;
    elements.newChatButton.disabled = isStreaming;
    renderConversationList();
    updateWorkspaceHeader(isStreaming ? "正在生成" : "准备就绪");
  }

  function setNotice(message = "") {
    elements.notice.textContent = message;
    elements.notice.hidden = !message;
  }

  function resetWorkspace() {
    if (state.isStreaming) {
      return;
    }
    state.currentConversationId = null;
    state.messages = [];
    setNotice();
    renderTranscript();
    renderConversationList();
    updateWorkspaceHeader();
    closeSidebar();
    elements.messageInput.focus();
  }

  async function selectConversation(conversationId) {
    if (state.isStreaming || conversationId === state.currentConversationId) {
      closeSidebar();
      return;
    }

    setNotice();
    elements.activeStatus.textContent = "正在加载";
    try {
      const response = await fetch(`/conversations/${encodeURIComponent(conversationId)}`);
      if (response.status === 404) {
        removeConversationFromIndex(conversationId);
        resetWorkspace();
        setNotice("这个会话已不存在");
        return;
      }
      if (!response.ok) {
        throw new Error("无法加载会话");
      }

      const payload = await response.json();
      state.currentConversationId = payload.conversation_id;
      state.messages = payload.messages.map((message) => ({
        role: message.role,
        content: message.content,
        state: "complete",
      }));
      renderTranscript();
      renderConversationList();
      updateWorkspaceHeader("已同步");
      closeSidebar();
    } catch (error) {
      setNotice(error.message || "无法加载会话");
      updateWorkspaceHeader("加载失败");
    }
  }

  async function sendMessage(rawMessage) {
    const message = rawMessage.trim();
    if (!message || state.isStreaming) {
      return;
    }

    const originalConversationId = state.currentConversationId;
    let pendingConversationId = originalConversationId;
    let usage = null;
    let completed = false;
    const userMessage = { role: "user", content: message, state: "complete" };
    const assistantMessage = {
      role: "assistant",
      content: "",
      state: "streaming",
      meta: "正在思考",
    };

    setNotice();
    appendMessage(userMessage);
    appendMessage(assistantMessage);
    elements.messageInput.value = "";
    resizeMessageInput();
    updateCharacterCount();
    setStreaming(true);

    const controller = new AbortController();
    state.abortController = controller;

    try {
      const body = { message };
      if (originalConversationId) {
        body.conversation_id = originalConversationId;
      }
      const response = await fetch("/chat/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        signal: controller.signal,
      });

      if (!response.ok) {
        throw new Error(await readErrorMessage(response));
      }
      if (!response.body) {
        throw new Error("浏览器没有收到响应流");
      }

      await consumeEventStream(response.body, (event, data) => {
        switch (event) {
          case "conversation":
            pendingConversationId = data.conversation_id;
            break;
          case "delta":
            assistantMessage.content += data.content || "";
            assistantMessage.meta = "正在生成";
            updateMessageElement(assistantMessage);
            break;
          case "usage":
            usage = data;
            break;
          case "done":
            completed = true;
            break;
          case "error":
            throw new StreamEventError(data.message || "流式回答失败");
          default:
            break;
        }
      });

      if (!completed || !pendingConversationId) {
        throw new StreamEventError("响应流在完成前结束");
      }

      assistantMessage.state = "complete";
      assistantMessage.meta = formatUsage(usage);
      updateMessageElement(assistantMessage);
      state.currentConversationId = pendingConversationId;
      upsertConversation(pendingConversationId, message);
    } catch (error) {
      const stopped = error.name === "AbortError";
      assistantMessage.state = stopped ? "stopped" : "error";
      assistantMessage.meta = stopped ? "已停止，本轮未保存" : "回答失败，本轮未保存";
      if (!assistantMessage.content) {
        assistantMessage.content = stopped ? "生成已停止。" : "暂时无法完成回答。";
      }
      updateMessageElement(assistantMessage);
      if (!originalConversationId) {
        state.currentConversationId = null;
      }
      if (!stopped) {
        setNotice(error.message || "流式回答失败");
      }
    } finally {
      state.abortController = null;
      setStreaming(false);
      updateWorkspaceHeader(completed ? "已同步" : "本轮未保存");
      elements.messageInput.focus();
    }
  }

  async function consumeEventStream(body, onEvent) {
    const reader = body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    try {
      while (true) {
        const { done, value } = await reader.read();
        buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
        buffer = buffer.replace(/\r\n/g, "\n");

        let frameBoundary = buffer.indexOf("\n\n");
        while (frameBoundary >= 0) {
          const frame = buffer.slice(0, frameBoundary);
          buffer = buffer.slice(frameBoundary + 2);
          dispatchSseFrame(frame, onEvent);
          frameBoundary = buffer.indexOf("\n\n");
        }

        if (done) {
          if (buffer.trim()) {
            dispatchSseFrame(buffer, onEvent);
          }
          return;
        }
      }
    } catch (error) {
      await reader.cancel().catch(() => {});
      throw error;
    } finally {
      reader.releaseLock();
    }
  }

  function dispatchSseFrame(frame, onEvent) {
    let eventName = "message";
    const dataLines = [];
    for (const line of frame.split("\n")) {
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trimStart());
      }
    }
    if (dataLines.length === 0) {
      return;
    }

    let data;
    try {
      data = JSON.parse(dataLines.join("\n"));
    } catch {
      throw new StreamEventError("服务端返回了无效的流式事件");
    }
    onEvent(eventName, data);
  }

  async function readErrorMessage(response) {
    try {
      const payload = await response.json();
      if (typeof payload.detail === "string") {
        return payload.detail;
      }
    } catch {
      // 非 JSON 错误响应统一使用状态码，不把原始 HTML 写入页面。
    }
    return `请求失败 (${response.status})`;
  }

  function formatUsage(usage) {
    if (!usage) {
      return "已保存";
    }
    const tokens = Number(usage.total_tokens) || 0;
    const modelCalls = Number(usage.model_calls) || 0;
    const toolCalls = Number(usage.tool_calls) || 0;
    return `${tokens} Tokens · ${modelCalls} 次模型调用 · ${toolCalls} 次工具调用`;
  }

  async function deleteCurrentConversation() {
    const conversationId = state.currentConversationId;
    if (!conversationId || state.isStreaming) {
      return;
    }

    elements.deleteButton.disabled = true;
    try {
      const response = await fetch(
        `/conversations/${encodeURIComponent(conversationId)}`,
        { method: "DELETE" },
      );
      if (!response.ok && response.status !== 404) {
        throw new Error("无法删除会话");
      }
      removeConversationFromIndex(conversationId);
      state.currentConversationId = null;
      state.messages = [];
      renderTranscript();
      updateWorkspaceHeader();
    } catch (error) {
      setNotice(error.message || "无法删除会话");
      updateWorkspaceHeader("删除失败");
    } finally {
      elements.deleteButton.disabled = !state.currentConversationId;
    }
  }

  function resizeMessageInput() {
    elements.messageInput.style.height = "auto";
    elements.messageInput.style.height = `${Math.min(elements.messageInput.scrollHeight, 160)}px`;
  }

  function updateCharacterCount() {
    const count = elements.messageInput.value.length;
    elements.characterCount.textContent = `${count} / 10000`;
    elements.sendButton.disabled = count === 0 || !elements.messageInput.value.trim();
  }

  function openSidebar() {
    elements.body.dataset.sidebarOpen = "true";
  }

  function closeSidebar() {
    elements.body.dataset.sidebarOpen = "false";
  }

  async function checkServiceHealth() {
    try {
      const response = await fetch("/health", { cache: "no-store" });
      if (!response.ok) {
        throw new Error();
      }
      elements.serviceStatus.dataset.state = "online";
      elements.serviceStatus.lastElementChild.textContent = "服务已连接";
    } catch {
      elements.serviceStatus.dataset.state = "offline";
      elements.serviceStatus.lastElementChild.textContent = "服务不可用";
    }
  }

  elements.composer.addEventListener("submit", (event) => {
    event.preventDefault();
    sendMessage(elements.messageInput.value);
  });

  elements.messageInput.addEventListener("input", () => {
    resizeMessageInput();
    updateCharacterCount();
  });

  elements.messageInput.addEventListener("keydown", (event) => {
    if (
      event.key === "Enter"
      && !event.shiftKey
      && !event.isComposing
    ) {
      event.preventDefault();
      elements.composer.requestSubmit();
    }
  });

  elements.stopButton.addEventListener("click", () => {
    state.abortController?.abort();
  });
  elements.newChatButton.addEventListener("click", resetWorkspace);
  elements.mobileMenuButton.addEventListener("click", openSidebar);
  elements.sidebarScrim.addEventListener("click", closeSidebar);
  elements.deleteButton.addEventListener("click", () => {
    if (state.currentConversationId) {
      elements.deleteDialog.returnValue = "";
      elements.deleteDialog.showModal();
    }
  });
  elements.deleteDialog.addEventListener("close", () => {
    if (elements.deleteDialog.returnValue === "confirm") {
      deleteCurrentConversation();
    }
  });

  for (const suggestion of document.querySelectorAll("[data-prompt]")) {
    suggestion.addEventListener("click", () => {
      sendMessage(suggestion.dataset.prompt || "");
    });
  }

  renderConversationList();
  renderTranscript();
  updateWorkspaceHeader();
  resizeMessageInput();
  updateCharacterCount();
  checkServiceHealth();
  elements.messageInput.focus();
})();
