const params = new URLSearchParams(window.location.search);
const caseId = params.get("id");

if (!caseId) {
  window.location.href = "dashboard.html";
}

const fieldIds = ["officer", "date", "location", "incident_type", "complainant", "suspect", "evidence", "notes", "status"];

async function loadCase() {
  const response = await apiFetch(`/cases/${caseId}`);
  if (!response) return;

  if (!response.ok) {
    document.getElementById("caseTitle").textContent = "Case not found";
    return;
  }

  const c = await response.json();

  document.getElementById("caseTitle").textContent = c.case_name || c.file_name || `Case #${c.id}`;
  document.getElementById("caseSubtitle").textContent = `Case #${c.id}`;

  fieldIds.forEach(f => {
    const el = document.getElementById(`f_${f}`);
    if (el) el.value = c[f] || (f === "status" ? "open" : "");
  });

  document.getElementById("rawTextBox").textContent = c.raw_text || "No extracted text available.";

  document.getElementById("m_id").textContent = c.id;
  document.getElementById("m_uploaded_by").textContent = c.uploaded_by || "—";
  document.getElementById("m_created_at").textContent = formatDateTime(c.created_at);
  document.getElementById("m_updated_at").textContent = formatDateTime(c.updated_at);
  document.getElementById("m_error_flag").textContent = c.error_flag ? "Yes" : "No";
  document.getElementById("m_error_reason").textContent = c.error_reason || "—";

  renderFiles(c.files || []);
}

function renderFiles(files) {
  const fileList = document.getElementById("fileList");
  if (!files.length) {
    fileList.innerHTML = `<div style="color:#5a6473; font-size:13px;">No source files recorded.</div>`;
    return;
  }

  fileList.innerHTML = files.map(f => `
    <div class="file-list-item">
      <div>
        <div class="file-name">${escapeHtml(f.file_name)}</div>
        <div class="file-meta">${f.file_type}${f.ocr_confidence !== null && f.ocr_confidence !== undefined ? ` · OCR ${f.ocr_confidence}%` : ''}${f.extraction_error ? ` · Error: ${escapeHtml(f.extraction_error)}` : ''}</div>
      </div>
    </div>
  `).join("");
}

function escapeHtml(str) {
  if (str === null || str === undefined) return "";
  const div = document.createElement("div");
  div.textContent = str;
  return div.innerHTML;
}

function formatDateTime(isoStr) {
  if (!isoStr) return "—";
  const d = new Date(isoStr);
  return d.toLocaleString("en-IN", { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

// ── Save ─────────────────────────────────────────────────────────────────

document.getElementById("saveBtn").addEventListener("click", async () => {
  const saveBtn = document.getElementById("saveBtn");
  const saveStatus = document.getElementById("saveStatus");

  const payload = {};
  fieldIds.forEach(f => {
    payload[f] = document.getElementById(`f_${f}`).value;
  });

  saveBtn.disabled = true;
  saveBtn.textContent = "Saving...";

  try {
    const response = await apiFetch(`/cases/${caseId}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });

    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Failed to save");

    saveStatus.textContent = "Saved successfully";
    saveStatus.style.color = "#4ade80";
    loadCase();

  } catch (err) {
    saveStatus.textContent = err.message;
    saveStatus.style.color = "#ff8080";
  } finally {
    saveBtn.disabled = false;
    saveBtn.textContent = "Save Changes";
    setTimeout(() => { saveStatus.textContent = ""; }, 3000);
  }
});

// ── Export PDF ───────────────────────────────────────────────────────────

document.getElementById("exportBtn").addEventListener("click", async () => {
  const exportBtn = document.getElementById("exportBtn");
  exportBtn.disabled = true;
  exportBtn.textContent = "Generating...";

  try {
    const response = await apiFetch(`/export/${caseId}`);
    if (!response || !response.ok) {
      throw new Error("Failed to generate PDF");
    }

    const blob = await response.blob();
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `case_${caseId}_report.pdf`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.URL.revokeObjectURL(url);

  } catch (err) {
    alert(err.message);
  } finally {
    exportBtn.disabled = false;
    exportBtn.textContent = "📄 Export PDF";
  }
});

// ── Delete ───────────────────────────────────────────────────────────────

document.getElementById("deleteBtn").addEventListener("click", async () => {
  if (!confirm("Are you sure you want to delete this case? This cannot be undone.")) return;

  const response = await apiFetch(`/cases/${caseId}`, { method: "DELETE" });
  if (!response) return;

  if (response.ok) {
    window.location.href = "dashboard.html";
  } else {
    const data = await response.json();
    alert(data.detail || "Failed to delete case");
  }
});

// ── Init ─────────────────────────────────────────────────────────────────

loadCase();