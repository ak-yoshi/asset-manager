/**
 * members.js - Members tab logic
 */
"use strict";

let membersData = [];
let groupsCache = [];
let positionsCache = [];

async function loadAllData() {
  const [mResp, gResp, pResp] = await Promise.all([
    apiFetch("/api/members"),
    apiFetch("/api/groups"),
    apiFetch("/api/positions"),
  ]);
  if (!mResp.ok || !gResp.ok || !pResp.ok) {
    showFlash("Failed to load member data", "danger");
    return;
  }
  membersData = (await mResp.json()).sort((a, b) => a.auth_id.localeCompare(b.auth_id));
  groupsCache = await gResp.json();
  positionsCache = await pResp.json();
  renderMembers(membersData);
  populateDropdowns();
}

function populateDropdowns() {
  // Group dropdowns
  const groupOptions = groupsCache
    .map((g) => `<option value="${escapeHtml(g.name)}">${escapeHtml(g.name)}</option>`)
    .join("");
  ["member-group-select", "edit-group-select"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.innerHTML = '<option value="">- Select Group -</option>' + groupOptions;
  });

  // Position dropdowns
  const posOpts = positionsCache
    .map((p) => `<option value="${escapeHtml(p.name)}">${escapeHtml(p.name)}</option>`)
    .join("");
  ["member-position-select", "edit-position-select"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.innerHTML = '<option value="">- Select Position -</option>' + posOpts;
  });

  // Supervisor select in edit modal
  const supSelect = document.getElementById("edit-supervisor");
  if (supSelect) {
    const adminPositionNames = new Set(
      positionsCache.filter((p) => p.is_admin).map((p) => p.name)
    );
    const supOptions = membersData
      .filter((m) => adminPositionNames.has(m.position_name))
      .map(
        (m) =>
          `<option value="${escapeHtml(m.auth_id)}">${escapeHtml(m.last_name)} ${escapeHtml(m.first_name)} (${escapeHtml(m.auth_id)})</option>`
      )
      .join("");
    supSelect.innerHTML = '<option value="">(None — admin members only)</option>' + supOptions;
  }
}

function getSupervisorName(authId) {
  if (!authId) return '<span class="text-muted">-</span>';
  const sup = membersData.find((x) => x.auth_id === authId);
  return sup ? escapeHtml(sup.last_name + " " + sup.first_name) : escapeHtml(authId);
}

function renderMembers(data) {
  const tbody = document.getElementById("members-tbody");
  if (!tbody) return;
  if (data.length === 0) {
    tbody.innerHTML = '<tr><td colspan="8" class="text-center text-muted">No active members.</td></tr>';
    return;
  }
  tbody.innerHTML = data
    .map(
      (m) => `
    <tr data-auth-id="${escapeHtml(m.auth_id)}">
      <td>${escapeHtml(m.auth_id)}</td>
      <td>${escapeHtml(m.last_name)}</td>
      <td>${escapeHtml(m.first_name)}</td>
      <td>${escapeHtml(m.email)}</td>
      <td>${escapeHtml(m.group_name)}</td>
      <td>${escapeHtml(m.position_name)}</td>
      <td>${getSupervisorName(m.supervisor_auth_id)}</td>
      <td class="btn-action-group">
        <button class="btn btn-sm btn-outline-secondary"
          onclick="openEditMember('${escapeHtml(m.auth_id)}')">Edit</button>
        <button class="btn btn-sm btn-outline-danger"
          onclick="confirmDelete('Delete member ${escapeHtml(m.auth_id)}?', () => deleteMember('${escapeHtml(m.auth_id)}'))">
          Delete
        </button>
      </td>
    </tr>`
    )
    .join("");
}

function openEditMember(authId) {
  const m = membersData.find((x) => x.auth_id === authId);
  if (!m) return;
  document.getElementById("edit-member-auth-id").value = m.auth_id;
  document.getElementById("edit-last-name").value = m.last_name;
  document.getElementById("edit-first-name").value = m.first_name;
  document.getElementById("edit-email").value = m.email;
  document.getElementById("edit-group-select").value = m.group_name;
  document.getElementById("edit-position-select").value = m.position_name;
  document.getElementById("edit-supervisor").value = m.supervisor_auth_id || "";
  new bootstrap.Modal(document.getElementById("editMemberModal")).show();
}

document.addEventListener("DOMContentLoaded", () => {
  loadAllData();

  // Search filter
  document.getElementById("member-search")?.addEventListener("input", (e) => {
    const q = e.target.value.toLowerCase();
    const filtered = membersData.filter(
      (m) =>
        m.auth_id.toLowerCase().includes(q) ||
        m.last_name.toLowerCase().includes(q) ||
        m.first_name.toLowerCase().includes(q) ||
        m.email.toLowerCase().includes(q)
    );
    renderMembers(filtered);
  });

  // Add member
  document.getElementById("save-member-btn")?.addEventListener("click", async () => {
    const form = document.getElementById("add-member-form");
    const data = Object.fromEntries(new FormData(form).entries());
    if (!data.supervisor_auth_id) data.supervisor_auth_id = null;
    const resp = await apiFetch("/api/members", { method: "POST", body: data });
    if (resp.ok) {
      bootstrap.Modal.getInstance(document.getElementById("addMemberModal"))?.hide();
      form.reset();
      showFlash("Member created.");
      loadAllData();
    } else {
      const err = await resp.json();
      showFlash(err.detail || "Failed to create member", "danger");
    }
  });

  // Update member
  document.getElementById("update-member-btn")?.addEventListener("click", async () => {
    const authId = document.getElementById("edit-member-auth-id").value;
    const supervisorVal = document.getElementById("edit-supervisor").value.trim();
    const body = {
      last_name: document.getElementById("edit-last-name").value,
      first_name: document.getElementById("edit-first-name").value,
      email: document.getElementById("edit-email").value,
      group_name: document.getElementById("edit-group-select").value,
      position_name: document.getElementById("edit-position-select").value,
      supervisor_auth_id: supervisorVal || null,
    };
    const resp = await apiFetch(`/api/members/${authId}`, { method: "PUT", body });
    if (resp.ok) {
      bootstrap.Modal.getInstance(document.getElementById("editMemberModal"))?.hide();
      showFlash("Member updated.");
      loadAllData();
    } else {
      const err = await resp.json();
      showFlash(err.detail || "Failed to update member", "danger");
    }
  });
});

async function deleteMember(authId) {
  const resp = await apiFetch(`/api/members/${authId}`, { method: "DELETE" });
  if (resp.ok || resp.status === 204) {
    showFlash("Member deleted.");
    loadAllData();
  } else {
    const err = await resp.json();
    showFlash(err.detail || "Failed to delete member", "danger");
  }
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}
