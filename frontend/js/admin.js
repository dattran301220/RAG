import {
  deleteDocument,
  initTheme,
  listDocuments,
  refreshHealthIndicator,
  reindexDocument,
  uploadDocument,
} from "./api.js";

initTheme();
refreshHealthIndicator();

const dropzone = document.getElementById("dropzone");
const fileInput = document.getElementById("fileInput");
const selectedFileLabel = document.getElementById("selectedFileLabel");
const uploadCourseId = document.getElementById("uploadCourseId");
const uploadBtn = document.getElementById("uploadBtn");
const uploadAlert = document.getElementById("uploadAlert");
const filterCourseInput = document.getElementById("filterCourseInput");
const refreshBtn = document.getElementById("refreshBtn");
const docsTableBody = document.getElementById("docsTableBody");
const kpiTotalDocs = document.getElementById("kpiTotalDocs");
const kpiCompletedDocs = document.getElementById("kpiCompletedDocs");
const kpiPendingDocs = document.getElementById("kpiPendingDocs");
const kpiTotalChunks = document.getElementById("kpiTotalChunks");

const uploadBtnDefaultHtml = uploadBtn.innerHTML;

let selectedFile = null;
let pollTimer = null;

function showAlert(message, type = "success") {
  uploadAlert.textContent = message;
  uploadAlert.className = `alert-banner show ${type}`;
}

function formatBytes(bytes) {
  if (!bytes) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  let idx = 0;
  let val = Number(bytes);
  while (val >= 1024 && idx < units.length - 1) {
    val /= 1024;
    idx += 1;
  }
  return `${val.toFixed(idx === 0 ? 0 : 1)} ${units[idx]}`;
}

function escapeHtml(text) {
  return String(text || "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function setFile(file) {
  selectedFile = file || null;
  if (selectedFile) {
    selectedFileLabel.textContent = `Đã chọn: ${selectedFile.name} (${formatBytes(selectedFile.size)})`;
    uploadBtn.disabled = false;
  } else {
    selectedFileLabel.textContent = "Chưa chọn tệp nào";
    uploadBtn.disabled = true;
  }
}

dropzone.addEventListener("click", () => fileInput.click());

dropzone.addEventListener("keydown", (e) => {
  if (e.key === "Enter" || e.key === " ") {
    e.preventDefault();
    fileInput.click();
  }
});

fileInput.addEventListener("change", () => {
  if (fileInput.files && fileInput.files[0]) {
    setFile(fileInput.files[0]);
  }
});

dropzone.addEventListener("dragover", (e) => {
  e.preventDefault();
  dropzone.classList.add("dragover");
});

dropzone.addEventListener("dragleave", () => {
  dropzone.classList.remove("dragover");
});

dropzone.addEventListener("drop", (e) => {
  e.preventDefault();
  dropzone.classList.remove("dragover");
  if (e.dataTransfer.files && e.dataTransfer.files[0]) {
    setFile(e.dataTransfer.files[0]);
  }
});

uploadBtn.addEventListener("click", async () => {
  if (!selectedFile) return;

  uploadBtn.disabled = true;
  uploadBtn.textContent = "Đang tải lên...";
  uploadAlert.className = "alert-banner";

  try {
    const res = await uploadDocument(selectedFile, uploadCourseId.value);
    showAlert(res.message || "Tải lên thành công, đang xử lý nền.", "success");
    setFile(null);
    fileInput.value = "";
    await loadDocuments();
  } catch (err) {
    showAlert(err.message, "error");
    uploadBtn.disabled = false;
  } finally {
    uploadBtn.innerHTML = uploadBtnDefaultHtml;
  }
});

function renderRows(docs) {
  if (!docs || docs.length === 0) {
    docsTableBody.innerHTML =
      '<tr><td colspan="7" style="text-align:center; color:var(--text-muted);">Chưa có tài liệu nào.</td></tr>';
    return;
  }

  docsTableBody.innerHTML = "";
  docs.forEach((doc) => {
    const tr = document.createElement("tr");
    const statusTitle = doc.error_message ? ` title="${escapeHtml(doc.error_message)}"` : "";
    tr.innerHTML = `
      <td><strong>${escapeHtml(doc.file_name)}</strong></td>
      <td>${escapeHtml((doc.file_type || "").toUpperCase())}</td>
      <td>${formatBytes(doc.file_size)}</td>
      <td>${escapeHtml(doc.course_id || "Tài liệu chung")}</td>
      <td>${Number(doc.chunks_count || 0)}</td>
      <td><span class="status-badge status-${escapeHtml(doc.status)}"${statusTitle}>${escapeHtml(doc.status)}</span></td>
      <td>
        <div class="action-btns">
          <button type="button" class="btn-sm btn-reindex" data-id="${escapeHtml(doc.id)}">Re-index</button>
          <button type="button" class="btn-sm danger btn-delete" data-id="${escapeHtml(doc.id)}" data-name="${escapeHtml(doc.file_name)}">Xóa</button>
        </div>
      </td>
    `;
    docsTableBody.appendChild(tr);
  });

  docsTableBody.querySelectorAll(".btn-reindex").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await reindexDocument(btn.dataset.id);
        showAlert("Đã đưa tài liệu vào hàng đợi xử lý lại.", "success");
        await loadDocuments();
      } catch (err) {
        showAlert(err.message, "error");
      }
    });
  });

  docsTableBody.querySelectorAll(".btn-delete").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const ok = window.confirm(`Xóa đồng bộ tài liệu "${btn.dataset.name}" khỏi hệ thống (Qdrant, MinIO, PostgreSQL)?`);
      if (!ok) return;
      try {
        await deleteDocument(btn.dataset.id);
        showAlert(`Đã xóa đồng bộ tài liệu "${btn.dataset.name}".`, "success");
        await loadDocuments();
      } catch (err) {
        showAlert(err.message, "error");
      }
    });
  });
}

async function loadDocuments() {
  try {
    const docs = await listDocuments(filterCourseInput.value.trim());
    renderRows(docs);

    if (kpiTotalDocs) kpiTotalDocs.textContent = String(docs.length);
    if (kpiCompletedDocs) {
      kpiCompletedDocs.textContent = String(docs.filter((d) => d.status === "COMPLETED").length);
    }
    if (kpiPendingDocs) {
      kpiPendingDocs.textContent = String(
        docs.filter((d) => d.status === "PENDING" || d.status === "PROCESSING").length
      );
    }
    if (kpiTotalChunks) {
      const totalChunks = docs.reduce((sum, d) => sum + Number(d.chunks_count || 0), 0);
      kpiTotalChunks.textContent = String(totalChunks);
    }

    const hasActive = docs.some((d) => d.status === "PENDING" || d.status === "PROCESSING");
    if (hasActive && !pollTimer) {
      pollTimer = setInterval(loadDocuments, 4000);
    } else if (!hasActive && pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  } catch (err) {
    docsTableBody.innerHTML = `<tr><td colspan="7" style="text-align:center; color:var(--danger);">${escapeHtml(err.message)}</td></tr>`;
  }
}

refreshBtn.addEventListener("click", loadDocuments);
filterCourseInput.addEventListener("change", loadDocuments);

loadDocuments();
