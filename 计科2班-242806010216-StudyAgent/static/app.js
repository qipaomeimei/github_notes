(function () {
  "use strict";

  const messagesEl = document.getElementById("messages");
  const inputEl = document.getElementById("input");
  const formEl = document.getElementById("composer");
  const sendBtn = document.getElementById("sendBtn");
  const resetBtn = document.getElementById("resetBtn");
  const modePill = document.getElementById("modePill");
  const modeText = document.getElementById("modeText");
  const modelText = document.getElementById("modelText");
  const todayText = document.getElementById("todayText");
  const aTotal = document.getElementById("aTotal");
  const tTotal = document.getElementById("tTotal");
  const tDone = document.getElementById("tDone");
  const dbHint = document.getElementById("dbHint");

  let sessionId = localStorage.getItem("studyagent_session") || "";
  if (!sessionId) {
    sessionId = (window.crypto && crypto.randomUUID)
      ? crypto.randomUUID()
      : "s-" + Date.now() + "-" + Math.random().toString(16).slice(2);
    localStorage.setItem("studyagent_session", sessionId);
  }

  let busy = false;

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatText(text) {
    return escapeHtml(text)
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/\n/g, "<br>");
  }

  function truncate(text, limit) {
    const max = limit || 360;
    const value = String(text == null ? "" : text);
    return value.length > max ? value.slice(0, max) + " …" : value;
  }

  function scrollToBottom() {
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  function addMessage(role, text, payload) {
    const wrap = document.createElement("div");
    wrap.className = "msg " + role;

    const avatar = document.createElement("div");
    avatar.className = "avatar";
    avatar.textContent = role === "user" ? "我" : "AI";

    const bubble = document.createElement("div");
    bubble.className = "bubble";

    const content = document.createElement("div");
    content.innerHTML = formatText(text);
    bubble.appendChild(content);

    if (payload) {
      const traceEl = renderTrace(payload.trace || [], (payload.pending_actions || []).length > 0);
      if (traceEl) bubble.appendChild(traceEl);
      if ((payload.pending_actions || []).length) {
        bubble.appendChild(renderPending(payload.pending_actions));
      }
      if (payload.stats) updateStats(payload.stats);
      if (payload.mode) setMode(payload.mode, payload.mode_label);
      if (payload.today) todayText.textContent = payload.today;
    }

    wrap.appendChild(avatar);
    wrap.appendChild(bubble);
    messagesEl.appendChild(wrap);
    scrollToBottom();
    return wrap;
  }

  function showTyping() {
    const wrap = document.createElement("div");
    wrap.className = "msg assistant";
    wrap.id = "typingMsg";
    wrap.innerHTML =
      '<div class="avatar">AI</div>' +
      '<div class="bubble"><span class="typing">正在调用工具与数据库' +
      "<i></i><i></i><i></i></span></div>";
    messagesEl.appendChild(wrap);
    scrollToBottom();
  }

  function hideTyping() {
    const el = document.getElementById("typingMsg");
    if (el) el.remove();
  }

  function resultSummary(result) {
    if (!result) return "无返回";
    if (result.status === "confirmation_required") {
      return "已生成待办草案，等待用户确认（未写库）";
    }
    if (result.ok && result.task_id) {
      return "任务写入成功，任务ID=" + result.task_id;
    }
    if (result.ok && Array.isArray(result.items)) {
      const names = result.items.slice(0, 4).map(function (item) {
        return item.title;
      }).join("、");
      return result.count + " 条" + (names ? "：" + names : "");
    }
    if (result.ok) return "执行成功";
    return result.error || "执行失败";
  }

  function renderTrace(trace, forceOpen) {
    const useful = trace.filter(function (entry) {
      return ["tool", "confirm", "error", "llm"].indexOf(entry.type) >= 0;
    });
    if (!useful.length) return null;

    const toolCount = useful.filter(function (entry) {
      return entry.type === "tool";
    }).length;

    const details = document.createElement("details");
    details.className = "trace";
    if (forceOpen) details.open = true;

    const summary = document.createElement("summary");
    summary.textContent = "工具调用轨迹 · " + toolCount + " 次工具调用";
    details.appendChild(summary);

    const list = document.createElement("ul");
    list.className = "trace-list";

    useful.forEach(function (entry) {
      const item = document.createElement("li");
      item.className = "trace-item";

      const row = document.createElement("div");
      row.className = "trace-row";

      const name = document.createElement("span");
      name.className = "trace-name";

      const status = document.createElement("span");
      status.className = "trace-status";

      if (entry.type === "tool") {
        name.textContent = entry.tool;
        const result = entry.result || {};
        if (result.status === "confirmation_required") {
          status.className += " info";
          status.textContent = "待确认";
        } else if (entry.ok) {
          status.className += " ok";
          status.textContent = "成功";
        } else {
          status.className += " fail";
          status.textContent = "失败";
        }
      } else if (entry.type === "llm") {
        name.textContent = "LLM";
        status.className += " info";
        status.textContent = "模型";
      } else if (entry.type === "confirm") {
        name.textContent = "用户确认";
        status.className += " info";
        status.textContent = entry.approved ? "已执行" : "已取消";
      } else {
        name.textContent = "Error";
        status.className += " fail";
        status.textContent = "异常";
      }

      const meta = document.createElement("span");
      meta.className = "trace-meta";
      if (entry.type === "tool") {
        meta.textContent = resultSummary(entry.result);
      } else if (entry.type === "llm") {
        meta.textContent = entry.model || "";
      } else if (entry.type === "confirm") {
        meta.textContent = entry.approved
          ? "成功 " + (entry.created_count || 0) + " 项 / 失败 " + (entry.failed_count || 0) + " 项"
          : "未发生数据库写入";
      } else {
        meta.textContent = truncate(entry.message || "", 120);
      }

      row.appendChild(status);
      row.appendChild(name);
      row.appendChild(meta);
      item.appendChild(row);

      if (entry.type === "tool") {
        const argsPre = document.createElement("pre");
        argsPre.textContent = "参数 " + JSON.stringify(entry.args || {});
        item.appendChild(argsPre);

        const resultPre = document.createElement("pre");
        resultPre.textContent =
          "结果 " + truncate(JSON.stringify(entry.result || {}, null, 0), 420);
        item.appendChild(resultPre);
      }

      list.appendChild(item);
    });

    details.appendChild(list);
    return details;
  }

  function renderPending(actions) {
    const card = document.createElement("div");
    card.className = "confirm-card";

    const title = document.createElement("div");
    title.className = "confirm-title";
    title.textContent = "待确认写操作 · 当前未写入数据库";
    card.appendChild(title);

    actions.forEach(function (action) {
      const args = action.args || {};
      const item = document.createElement("div");
      item.className = "confirm-item";
      item.innerHTML =
        "<b>" + escapeHtml(args.title || "") + "</b><br>" +
        "课程：" + escapeHtml(args.course || "") +
        " · 截止：" + escapeHtml(args.due_at || "") +
        " · 优先级：" + escapeHtml(args.priority || "");
      card.appendChild(item);

      if (action.duplicate_warning) {
        const warn = document.createElement("div");
        warn.className = "dup-warn";
        warn.textContent = "检测到同名、同课程、同截止日期的未完成任务，确认时会被判为重复并阻止写入。";
        card.appendChild(warn);
      }

      const actionsRow = document.createElement("div");
      actionsRow.className = "confirm-actions";

      const okBtn = document.createElement("button");
      okBtn.type = "button";
      okBtn.className = "btn small ok-btn";
      okBtn.textContent = "确认创建";
      okBtn.addEventListener("click", function () {
        submitConfirm([action.id], true, card);
      });

      const cancelBtn = document.createElement("button");
      cancelBtn.type = "button";
      cancelBtn.className = "btn small cancel-btn";
      cancelBtn.textContent = "取消";
      cancelBtn.addEventListener("click", function () {
        submitConfirm([action.id], false, card);
      });

      actionsRow.appendChild(okBtn);
      actionsRow.appendChild(cancelBtn);
      card.appendChild(actionsRow);
    });

    return card;
  }

  async function submitConfirm(actionIds, approve, card) {
    if (busy) return;
    const buttons = card.querySelectorAll("button");
    buttons.forEach(function (button) { button.disabled = true; });

    addMessage("user", approve ? "确认创建" : "取消创建");
    busy = true;
    sendBtn.disabled = true;
    showTyping();

    try {
      const data = await fetchJSON("/api/confirm", {
        method: "POST",
        body: JSON.stringify({
          session_id: sessionId,
          action_ids: actionIds,
          approve: approve
        })
      });
      hideTyping();
      card.remove();
      addMessage("assistant", data.reply || "已处理。", data);
    } catch (error) {
      hideTyping();
      buttons.forEach(function (button) { button.disabled = false; });
      addMessage("assistant", "确认操作失败：" + error.message);
    } finally {
      busy = false;
      sendBtn.disabled = false;
      scrollToBottom();
    }
  }

  async function sendMessage(text) {
    const value = (text || "").trim();
    if (!value || busy) return;

    addMessage("user", value);
    busy = true;
    sendBtn.disabled = true;
    showTyping();

    try {
      const data = await fetchJSON("/api/chat", {
        method: "POST",
        body: JSON.stringify({ session_id: sessionId, message: value })
      });
      hideTyping();
      addMessage("assistant", data.reply || "没有收到回复。", data);
    } catch (error) {
      hideTyping();
      addMessage("assistant", "请求失败：" + error.message + "。请确认服务已启动。");
    } finally {
      busy = false;
      sendBtn.disabled = false;
      scrollToBottom();
    }
  }

  async function fetchJSON(url, options) {
    const response = await fetch(url, {
      headers: { "Content-Type": "application/json" },
      ...options
    });
    if (!response.ok) {
      let detail = "";
      try {
        const data = await response.json();
        detail = data.error || "";
      } catch (ignored) { /* 忽略非 JSON 响应 */ }
      throw new Error(detail || ("HTTP " + response.status));
    }
    return response.json();
  }

  function updateStats(stats) {
    if (!stats) return;
    aTotal.textContent = stats.assignments.total;
    tTotal.textContent = stats.tasks.total;
    tDone.textContent = stats.tasks.completed;
    dbHint.textContent =
      "作业未完成 " + stats.assignments.unfinished + " 项 · 待办未完成 " +
      (stats.tasks.pending + stats.tasks.doing) + " 项";
  }

  function setMode(mode, label) {
    const text = label || (mode === "llm" ? "在线大模型" : "离线规划器");
    modePill.textContent = text;
    modeText.textContent = text;
    modePill.classList.toggle("llm", mode === "llm");
  }

  function addWelcome() {
    addMessage(
      "assistant",
      "你好，我是 StudyAgent。我可以查询真实课程作业与待办、生成学习计划，" +
      "并在你**明确确认**后创建待办。\n\n" +
      "试试问我：“下周哪些课程有作业到期？” 或 “我每天可学习2小时，帮我制定下周计划”。\n" +
      "说明：所有查询与写入都通过真实工具访问 SQLite；未经确认不会写库。"
    );
  }

  async function resetSession() {
    if (busy) return;
    try {
      const data = await fetchJSON("/api/reset", {
        method: "POST",
        body: JSON.stringify({ session_id: sessionId })
      });
      messagesEl.innerHTML = "";
      addWelcome();
      updateStats(data.stats);
      if (data.today) todayText.textContent = data.today;
    } catch (error) {
      addMessage("assistant", "重置会话失败：" + error.message);
    }
  }

  function autoResize() {
    inputEl.style.height = "auto";
    inputEl.style.height = Math.min(inputEl.scrollHeight, 120) + "px";
  }

  formEl.addEventListener("submit", function (event) {
    event.preventDefault();
    const value = inputEl.value;
    inputEl.value = "";
    autoResize();
    sendMessage(value);
  });

  inputEl.addEventListener("keydown", function (event) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      formEl.requestSubmit();
    }
  });
  inputEl.addEventListener("input", autoResize);

  resetBtn.addEventListener("click", resetSession);

  document.querySelectorAll(".chip").forEach(function (chip) {
    chip.addEventListener("click", function () {
      inputEl.value = chip.getAttribute("data-q") || "";
      autoResize();
      inputEl.focus();
      formEl.requestSubmit();
    });
  });

  addWelcome();
  if (window.location.protocol === "file:") {
    setMode("offline", "未启动服务");
    todayText.textContent = "未连接";
    modeText.textContent = "未连接";
    modelText.textContent = "未连接";
    inputEl.disabled = true;
    sendBtn.disabled = true;
    inputEl.placeholder = "请先运行 python app.py，再访问 http://127.0.0.1:5000";
    addMessage(
      "assistant",
      "检测到你直接打开了 HTML 文件，后端服务未启动，因此无法查询或写入数据。\n\n" +
      "请回到项目根目录，在终端依次运行：\n" +
      "1. `python database/init_db.py`\n" +
      "2. `python app.py`\n\n" +
      "然后访问 **http://127.0.0.1:5000**。\n" +
      "注意：不要直接双击 templates/index.html。"
    );
    return;
  }

  fetchJSON("/api/overview")
    .then(function (data) {
      updateStats(data.stats);
      setMode(data.mode, data.mode_label);
      todayText.textContent = data.today;
      if (data.model) modelText.textContent = data.model;
    })
    .catch(function (error) {
      setMode("offline", "未连接");
      todayText.textContent = "未连接";
      modeText.textContent = "未连接";
      modelText.textContent = "未连接";
      addMessage(
        "assistant",
        "无法连接后端（" + error.message + "）。请确认已在项目根目录运行 `python app.py`，" +
        "并通过 **http://127.0.0.1:5000** 访问。"
      );
    });
})();
