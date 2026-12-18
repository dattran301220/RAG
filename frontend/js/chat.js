import { initTheme, refreshHealthIndicator, streamChat } from "./api.js";

initTheme();
refreshHealthIndicator();

const chatMessages = document.getElementById("chatMessages");
const welcomeCard = document.getElementById("welcomeCard");
const chatForm = document.getElementById("chatForm");
const questionInput = document.getElementById("questionInput");
const sendBtn = document.getElementById("sendBtn");
const courseFilter = document.getElementById("courseFilter");
const topKRange = document.getElementById("topKRange");
const topKVal = document.getElementById("topKVal");
const thresholdRange = document.getElementById("thresholdRange");
const thresholdVal = document.getElementById("thresholdVal");
const sidebarToggle = document.getElementById("sidebarToggle");
const chatSidebar = document.getElementById("chatSidebar");
const sidebarBackdrop = document.getElementById("sidebarBackdrop");

let isStreaming = false;

function setSidebarOpen(open) {
  if (!chatSidebar || !sidebarBackdrop || !sidebarToggle) return;
  chatSidebar.classList.toggle("open", open);
  sidebarBackdrop.classList.toggle("open", open);
  sidebarToggle.setAttribute("aria-expanded", String(open));
}

if (sidebarToggle) {
  sidebarToggle.addEventListener("click", () => {
    const isOpen = chatSidebar.classList.contains("open");
    setSidebarOpen(!isOpen);
  });
}

if (sidebarBackdrop) {
  sidebarBackdrop.addEventListener("click", () => setSidebarOpen(false));
}

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") setSidebarOpen(false);
});

topKRange.addEventListener("input", () => {
  topKVal.textContent = topKRange.value;
});

thresholdRange.addEventListener("input", () => {
  thresholdVal.textContent = Number(thresholdRange.value).toFixed(2);
});

document.querySelectorAll(".sample-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    questionInput.value = btn.dataset.prompt || "";
    questionInput.style.height = "auto";
    questionInput.style.height = `${Math.min(questionInput.scrollHeight, 160)}px`;
    setSidebarOpen(false);
    questionInput.focus();
  });
});

questionInput.addEventListener("input", () => {
  questionInput.style.height = "auto";
  questionInput.style.height = `${Math.min(questionInput.scrollHeight, 160)}px`;
});

questionInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    chatForm.requestSubmit();
  }
});

function escapeHtml(text) {
  return text
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function renderAcademicMarkdown(rawText) {
  let html = escapeHtml(rawText);

  // Code blocks ```...```
  html = html.replace(/```([\s\S]*?)```/g, (_, code) => `<pre><code>${code.trim()}</code></pre>`);
  // Inline code `...`
  html = html.replace(/`([^`]+)`/g, "<code>$1</code>");
  // Bold **...**
  html = html.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  // Highlight academic citations [Tên tài liệu, Trang X]
  html = html.replace(/\[([^\]]+,\s*Trang\s*\d+)\]/gi, '<span class="citation-badge">[$1]</span>');
  // Line breaks
  html = html.replace(/\n/g, "<br />");

  return html;
}

function appendUserMessage(text) {
  if (welcomeCard) welcomeCard.remove();
  const row = document.createElement("div");
  row.className = "msg-row user";
  const bubble = document.createElement("div");
  bubble.className = "msg-bubble";
  bubble.textContent = text;
  row.appendChild(bubble);
  chatMessages.appendChild(row);
  chatMessages.scrollTop = chatMessages.scrollHeight;
}

function createAssistantMessageShell() {
  const row = document.createElement("div");
  row.className = "msg-row assistant";

  const bubble = document.createElement("div");
  bubble.className = "msg-bubble";

  const contentEl = document.createElement("div");
  contentEl.innerHTML = '<span class="cursor-blink"></span>';

  const citationsBox = document.createElement("div");
  citationsBox.className = "citations-box";
  citationsBox.style.display = "none";

  bubble.appendChild(contentEl);
  bubble.appendChild(citationsBox);
  row.appendChild(bubble);
  chatMessages.appendChild(row);
  chatMessages.scrollTop = chatMessages.scrollHeight;

  return { contentEl, citationsBox };
}

function renderCitations(citationsBox, citations) {
  if (!citations || citations.length === 0) return;

  citationsBox.style.display = "block";
  const toggleBtn = document.createElement("button");
  toggleBtn.type = "button";
  toggleBtn.className = "citations-toggle";
  toggleBtn.textContent = `Nguồn trích dẫn (${citations.length} đoạn tham khảo) — Bấm để ẩn/hiện`;

  const list = document.createElement("div");
  list.className = "citations-list";

  citations.forEach((c, idx) => {
    const card = document.createElement("div");
    card.className = "citation-card";
    const scorePct = Math.round((Number(c.score) || 0) * 100);
    card.innerHTML = `
      <div class="citation-meta">
        <span>[${idx + 1}] ${escapeHtml(c.file_name || "Tài liệu")} — Trang ${escapeHtml(String(c.page_number ?? "?"))}</span>
        <span class="citation-score">${scorePct}% khớp</span>
      </div>
      <div class="citation-snippet">${escapeHtml(c.chunk_text || "")}</div>
    `;
    list.appendChild(card);
  });

  toggleBtn.addEventListener("click", () => {
    list.classList.toggle("collapsed");
  });

  citationsBox.appendChild(toggleBtn);
  citationsBox.appendChild(list);
}

chatForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  if (isStreaming) return;

  const question = questionInput.value.trim();
  if (!question) return;

  isStreaming = true;
  sendBtn.disabled = true;
  questionInput.value = "";
  questionInput.style.height = "auto";

  appendUserMessage(question);
  const { contentEl, citationsBox } = createAssistantMessageShell();
  let accumulated = "";

  try {
    await streamChat(
      {
        question,
        courseId: courseFilter.value.trim() || null,
        topK: topKRange.value,
        scoreThreshold: thresholdRange.value,
      },
      {
        onCitations: (citations) => {
          renderCitations(citationsBox, citations);
        },
        onToken: (token) => {
          accumulated += token;
          contentEl.innerHTML = `${renderAcademicMarkdown(accumulated)}<span class="cursor-blink"></span>`;
          chatMessages.scrollTop = chatMessages.scrollHeight;
        },
        onDone: () => {
          contentEl.innerHTML = accumulated
            ? renderAcademicMarkdown(accumulated)
            : "<em>Không nhận được nội dung phản hồi.</em>";
        },
        onError: (detail) => {
          contentEl.innerHTML = `<span style="color: var(--danger);">Lỗi: ${escapeHtml(detail)}</span>`;
        },
      }
    );
  } catch (err) {
    contentEl.innerHTML = `<span style="color: var(--danger);">Không thể kết nối máy chủ: ${escapeHtml(err.message)}</span>`;
  } finally {
    isStreaming = false;
    sendBtn.disabled = false;
    questionInput.focus();
  }
});
