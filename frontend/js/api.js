const API_BASE =
  window.location.port === "80" || window.location.port === ""
    ? "/api/v1"
    : "http://localhost:8000/api/v1";

export function initTheme(toggleBtnId = "themeToggle") {
  const saved = localStorage.getItem("academic_rag_theme") || "light";
  document.documentElement.setAttribute("data-theme", saved);

  const btn = document.getElementById(toggleBtnId);
  if (!btn) return;

  const updateLabel = (theme) => {
    btn.textContent = theme === "dark" ? "Chế độ sáng" : "Chế độ tối";
  };
  updateLabel(saved);

  btn.addEventListener("click", () => {
    const current = document.documentElement.getAttribute("data-theme");
    const next = current === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("academic_rag_theme", next);
    updateLabel(next);
  });
}

export async function refreshHealthIndicator(dotId = "healthDot", textId = "healthText") {
  const dot = document.getElementById(dotId);
  const label = document.getElementById(textId);
  if (!dot || !label) return;

  try {
    const res = await fetch(`${API_BASE}/health`);
    if (!res.ok) throw new Error("Health endpoint error");
    const data = await res.json();
    if (data.status === "healthy") {
      dot.className = "health-dot ok";
      label.textContent = "Hệ thống sẵn sàng";
    } else {
      dot.className = "health-dot warn";
      label.textContent = "Một số dịch vụ gián đoạn";
    }
  } catch {
    dot.className = "health-dot err";
    label.textContent = "Mất kết nối API";
  }
}

export async function listDocuments(courseId = "") {
  const url = courseId
    ? `${API_BASE}/documents?course_id=${encodeURIComponent(courseId)}`
    : `${API_BASE}/documents`;
  const res = await fetch(url);
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || "Không thể tải danh sách tài liệu.");
  }
  return res.json();
}

export async function uploadDocument(file, courseId = "") {
  const formData = new FormData();
  formData.append("file", file);
  if (courseId && courseId.trim()) {
    formData.append("course_id", courseId.trim());
  }

  const res = await fetch(`${API_BASE}/documents/upload`, {
    method: "POST",
    body: formData,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || "Tải lên tài liệu thất bại.");
  }
  return res.json();
}

export async function reindexDocument(docId) {
  const res = await fetch(`${API_BASE}/documents/${encodeURIComponent(docId)}/reindex`, {
    method: "POST",
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || "Không thể kích hoạt re-index.");
  }
  return res.json();
}

export async function deleteDocument(docId) {
  const res = await fetch(`${API_BASE}/documents/${encodeURIComponent(docId)}`, {
    method: "DELETE",
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || "Không thể xóa tài liệu.");
  }
  return res.json();
}

export async function streamChat(
  { question, courseId = null, topK = 5, scoreThreshold = 0.45 },
  { onCitations, onToken, onDone, onError }
) {
  const res = await fetch(`${API_BASE}/chat/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      question,
      course_id: courseId || null,
      top_k: Number(topK),
      score_threshold: Number(scoreThreshold),
    }),
  });

  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Lỗi máy chủ (${res.status})`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n\n");
    buffer = lines.pop() || "";

    for (const block of lines) {
      const trimmed = block.trim();
      if (!trimmed.startsWith("data: ")) continue;
      const jsonStr = trimmed.slice(6);
      try {
        const evt = JSON.parse(jsonStr);
        if (evt.type === "citations" && onCitations) {
          onCitations(evt.citations || []);
        } else if (evt.type === "token" && onToken) {
          onToken(evt.token || "");
        } else if (evt.type === "done" && onDone) {
          onDone();
        } else if (evt.type === "error" && onError) {
          onError(evt.detail || "Lỗi trong lúc sinh câu trả lời.");
        }
      } catch (e) {
        console.warn("SSE parse warning:", e);
      }
    }
  }
}
