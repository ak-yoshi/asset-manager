/**
 * positions.js - Positions tab logic
 */
"use strict";

let positionsData = [];

async function loadPositions() {
  const resp = await apiFetch("/api/positions");
  if (!resp.ok) {
    showFlash("Failed to load positions", "danger");
    return;
  }
  positionsData = (await resp.json()).sort((a, b) => a.id - b.id);
  renderPositions();
}

function renderPositions() {
  const tbody = document.getElementById("positions-tbody");
  if (!tbody) return;
  if (positionsData.length === 0) {
    tbody.innerHTML = '<tr><td colspan="3" class="text-center text-muted">No positions found.</td></tr>';
    return;
  }
  tbody.innerHTML = positionsData
    .map(
      (p) => `
    <tr data-id="${p.id}">
      <td>${escapeHtml(p.name)}</td>
      <td>${p.is_admin ? '<span class="badge bg-warning text-dark">Admin</span>' : ""}</td>
      <td class="btn-action-group">
        <button class="btn btn-sm btn-outline-secondary" onclick="openEditPosition(${p.id})">Edit</button>
        <button class="btn btn-sm btn-outline-danger"
          onclick="confirmDelete('Delete position &quot;${escapeHtml(p.name)}&quot;?', () => deletePosition(${p.id}))">
          Delete
        </button>
      </td>
    </tr>`
    )
    .join("");
}

function openEditPosition(id) {
  const p = positionsData.find((x) => x.id === id);
  if (!p) return;
  document.getElementById("edit-position-id").value = p.id;
  document.getElementById("edit-position-name").value = p.name;
  document.getElementById("edit-position-is-admin").checked = p.is_admin;
  new bootstrap.Modal(document.getElementById("editPositionModal")).show();
}

document.addEventListener("DOMContentLoaded", () => {
  loadPositions();

  document.getElementById("save-position-btn")?.addEventListener("click", async () => {
    const name = document.getElementById("new-position-name").value.trim();
    const is_admin = document.getElementById("new-position-is-admin").checked;
    if (!name) return;
    const resp = await apiFetch("/api/positions", { method: "POST", body: { name, is_admin } });
    if (resp.ok) {
      bootstrap.Modal.getInstance(document.getElementById("addPositionModal"))?.hide();
      document.getElementById("new-position-name").value = "";
      document.getElementById("new-position-is-admin").checked = false;
      showFlash("Position created.");
      loadPositions();
    } else {
      const err = await resp.json();
      showFlash(err.detail || "Failed to create position", "danger");
    }
  });

  document.getElementById("update-position-btn")?.addEventListener("click", async () => {
    const id = document.getElementById("edit-position-id").value;
    const name = document.getElementById("edit-position-name").value.trim();
    const is_admin = document.getElementById("edit-position-is-admin").checked;
    if (!name) return;
    const resp = await apiFetch(`/api/positions/${id}`, { method: "PUT", body: { name, is_admin } });
    if (resp.ok) {
      bootstrap.Modal.getInstance(document.getElementById("editPositionModal"))?.hide();
      showFlash("Position updated.");
      loadPositions();
    } else {
      const err = await resp.json();
      showFlash(err.detail || "Failed to update position", "danger");
    }
  });
});

async function deletePosition(id) {
  const resp = await apiFetch(`/api/positions/${id}`, { method: "DELETE" });
  if (resp.ok || resp.status === 204) {
    showFlash("Position deleted.");
    loadPositions();
  } else {
    const err = await resp.json();
    showFlash(err.detail || "Failed to delete position", "danger");
  }
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}
