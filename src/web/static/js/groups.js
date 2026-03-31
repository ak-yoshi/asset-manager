/**
 * groups.js - Groups tab logic (with per-column sort & filter)
 */
"use strict";

let groupsData = [];
let groupSort = { key: "name", dir: 1 };
let groupFilters = {};

async function loadGroups() {
  const resp = await apiFetch("/api/groups");
  if (!resp.ok) {
    showFlash("Failed to load groups", "danger");
    return;
  }
  groupsData = await resp.json();
  applyGroupSortFilter();
}

function groupFieldValue(g, key) {
  return String(g[key] ?? "");
}

function applyGroupSortFilter() {
  let data = groupsData.slice();

  for (const [key, val] of Object.entries(groupFilters)) {
    if (!val) continue;
    const q = val.toLowerCase();
    data = data.filter((g) => groupFieldValue(g, key).toLowerCase().includes(q));
  }

  const { key, dir } = groupSort;
  data.sort((a, b) => {
    const av = groupFieldValue(a, key);
    const bv = groupFieldValue(b, key);
    if (key === "id") return dir * (Number(av) - Number(bv));
    return dir * av.localeCompare(bv, "ja");
  });

  renderGroups(data);
  updateGroupSortIcons();
}

function updateGroupSortIcons() {
  document.querySelectorAll("#groups-table th[data-col]").forEach((th) => {
    const btn = th.querySelector(".sort-btn");
    if (!btn) return;
    const col = th.dataset.col;
    if (col === groupSort.key) {
      btn.textContent = groupSort.dir === 1 ? "▲" : "▼";
      btn.classList.add("active-sort");
    } else {
      btn.textContent = "⇅";
      btn.classList.remove("active-sort");
    }
  });
}

function renderGroups(data) {
  const tbody = document.getElementById("groups-tbody");
  if (!tbody) return;
  if (data.length === 0) {
    tbody.innerHTML = '<tr><td colspan="2" class="text-center text-muted">No groups found.</td></tr>';
    return;
  }
  tbody.innerHTML = data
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

  // Column sort
  document.querySelectorAll("#groups-table th[data-col]").forEach((th) => {
    th.querySelector(".sort-btn")?.addEventListener("click", () => {
      const col = th.dataset.col;
      if (groupSort.key === col) {
        groupSort.dir *= -1;
      } else {
        groupSort = { key: col, dir: 1 };
      }
      applyGroupSortFilter();
    });
  });

  // Column filter
  document.querySelectorAll("#groups-table th[data-col] .col-filter").forEach((input) => {
    input.addEventListener("input", (e) => {
      const col = e.target.closest("th").dataset.col;
      groupFilters[col] = e.target.value;
      applyGroupSortFilter();
    });
  });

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
