/**
 * positions.js - Positions tab logic (with per-column sort & filter)
 */
"use strict";

let positionsData = [];
let positionSort = { key: "name", dir: 1 };
let positionFilters = {};

async function loadPositions() {
  const resp = await apiFetch("/api/positions");
  if (!resp.ok) {
    showFlash("Failed to load positions", "danger");
    return;
  }
  positionsData = await resp.json();
  applyPositionSortFilter();
}

function positionFieldValue(p, key) {
  if (key === "is_admin") return p.is_admin ? "admin" : "";
  return String(p[key] ?? "");
}

function applyPositionSortFilter() {
  let data = positionsData.slice();

  for (const [key, val] of Object.entries(positionFilters)) {
    if (!val) continue;
    const q = val.toLowerCase();
    data = data.filter((p) => positionFieldValue(p, key).toLowerCase().includes(q));
  }

  const { key, dir } = positionSort;
  data.sort((a, b) => {
    const av = positionFieldValue(a, key);
    const bv = positionFieldValue(b, key);
    if (key === "id") return dir * (Number(a.id) - Number(b.id));
    return dir * av.localeCompare(bv, "ja");
  });

  renderPositions(data);
  updatePositionSortIcons();
}

function updatePositionSortIcons() {
  document.querySelectorAll("#positions-table th[data-col]").forEach((th) => {
    const btn = th.querySelector(".sort-btn");
    if (!btn) return;
    const col = th.dataset.col;
    if (col === positionSort.key) {
      btn.textContent = positionSort.dir === 1 ? "▲" : "▼";
      btn.classList.add("active-sort");
    } else {
      btn.textContent = "⇅";
      btn.classList.remove("active-sort");
    }
  });
}

function renderPositions(data) {
  const tbody = document.getElementById("positions-tbody");
  if (!tbody) return;
  if (data.length === 0) {
    tbody.innerHTML = '<tr><td colspan="3" class="text-center text-muted">No positions found.</td></tr>';
    return;
  }
  tbody.innerHTML = data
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

  // Column sort
  document.querySelectorAll("#positions-table th[data-col]").forEach((th) => {
    th.querySelector(".sort-btn")?.addEventListener("click", () => {
      const col = th.dataset.col;
      if (positionSort.key === col) {
        positionSort.dir *= -1;
      } else {
        positionSort = { key: col, dir: 1 };
      }
      applyPositionSortFilter();
    });
  });

  // Column filter
  document.querySelectorAll("#positions-table th[data-col] .col-filter").forEach((input) => {
    input.addEventListener("input", (e) => {
      const col = e.target.closest("th").dataset.col;
      positionFilters[col] = e.target.value;
      applyPositionSortFilter();
    });
  });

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
