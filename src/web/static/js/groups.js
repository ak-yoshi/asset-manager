/**
 * groups.js - Groups tab logic
 */
"use strict";

let groupsData = [];

async function loadGroups() {
  const resp = await apiFetch("/api/groups");
  if (!resp.ok) {
    showFlash("Failed to load groups", "danger");
    return;
  }
  groupsData = (await resp.json()).sort((a, b) => a.id - b.id);
  renderGroups();
}

function renderGroups() {
  const tbody = document.getElementById("groups-tbody");
  if (!tbody) return;
  if (groupsData.length === 0) {
    tbody.innerHTML = '<tr><td colspan="2" class="text-center text-muted">No groups found.</td></tr>';
    return;
  }
  tbody.innerHTML = groupsData
    .map(
      (g) => `
    <tr data-id="${g.id}">
      <td>${escapeHtml(g.name)}</td>
      <td class="btn-action-group">
        <button class="btn btn-sm btn-outline-secondary" onclick="openEditGroup(${g.id})">Edit</button>
        <button class="btn btn-sm btn-outline-danger"
          onclick="confirmDelete('Delete group &quot;${escapeHtml(g.name)}&quot;?', () => deleteGroup(${g.id}))">
          Delete
        </button>
      </td>
    </tr>`
    )
    .join("");
}

function openEditGroup(id) {
  const g = groupsData.find((x) => x.id === id);
  if (!g) return;
  document.getElementById("edit-group-id").value = g.id;
  document.getElementById("edit-group-name").value = g.name;
  new bootstrap.Modal(document.getElementById("editGroupModal")).show();
}

document.addEventListener("DOMContentLoaded", () => {
  loadGroups();

  document.getElementById("save-group-btn")?.addEventListener("click", async () => {
    const name = document.getElementById("new-group-name").value.trim();
    if (!name) return;
    const resp = await apiFetch("/api/groups", { method: "POST", body: { name } });
    if (resp.ok) {
      bootstrap.Modal.getInstance(document.getElementById("addGroupModal"))?.hide();
      document.getElementById("new-group-name").value = "";
      showFlash("Group created.");
      loadGroups();
    } else {
      const err = await resp.json();
      showFlash(err.detail || "Failed to create group", "danger");
    }
  });

  document.getElementById("update-group-btn")?.addEventListener("click", async () => {
    const id = document.getElementById("edit-group-id").value;
    const name = document.getElementById("edit-group-name").value.trim();
    if (!name) return;
    const resp = await apiFetch(`/api/groups/${id}`, { method: "PUT", body: { name } });
    if (resp.ok) {
      bootstrap.Modal.getInstance(document.getElementById("editGroupModal"))?.hide();
      showFlash("Group updated.");
      loadGroups();
    } else {
      const err = await resp.json();
      showFlash(err.detail || "Failed to update group", "danger");
    }
  });
});

async function deleteGroup(id) {
  const resp = await apiFetch(`/api/groups/${id}`, { method: "DELETE" });
  if (resp.ok || resp.status === 204) {
    showFlash("Group deleted.");
    loadGroups();
  } else {
    const err = await resp.json();
    showFlash(err.detail || "Failed to delete group", "danger");
  }
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}
