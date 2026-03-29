/**
 * assets.js - Dynamic Asset tables tab logic
 */
"use strict";

async function loadAssetTables() {
  const resp = await apiFetch("/api/asset-tables");
  if (!resp.ok) {
    showFlash("Failed to load asset tables", "danger");
    return;
  }
  const tables = await resp.json();

  const navContainer = document.getElementById("asset-tabs-nav-container");
  const paneContainer = document.getElementById("asset-tabs-pane-container");
  if (!navContainer || !paneContainer) return;

  navContainer.innerHTML = "";
  paneContainer.innerHTML = "";

  for (const tbl of tables) {
    const safeId = `asset-tab-${tbl.table_name}`;

    // Nav tab
    const li = document.createElement("li");
    li.className = "nav-item";
    li.innerHTML = `<button class="nav-link" id="${safeId}-btn"
      data-bs-toggle="tab" data-bs-target="#${safeId}-pane"
      type="button" role="tab">${escapeHtml(tbl.table_name)}</button>`;
    navContainer.appendChild(li);

    // Tab pane (safe HTML is built in buildAssetTabHtml)
    const pane = document.createElement("div");
    pane.className = "tab-pane fade";
    pane.id = `${safeId}-pane`;
    pane.setAttribute("role", "tabpanel");
    pane.innerHTML = buildAssetTabHtml(tbl.table_name);
    paneContainer.appendChild(pane);

    loadAssets(tbl.table_name);
    wireAddAsset(tbl.table_name);
    wireEditAsset(tbl.table_name);
  }

  document.getElementById("save-asset-table-btn")?.addEventListener("click", createAssetTable);
}

function buildAssetTabHtml(tableName) {
  const safeTable = escapeHtml(tableName);
  return `
    <div class="d-flex justify-content-between align-items-center mb-2 mt-2">
      <h5 class="mb-0">${safeTable}</h5>
      <button class="btn btn-sm btn-primary"
        data-bs-toggle="modal"
        data-bs-target="#addAssetModal-${safeTable}">
        + Add Asset
      </button>
    </div>
    <div class="table-responsive">
      <table class="table table-hover table-sm">
        <thead class="table-dark">
          <tr>
            <th>ID</th><th>Asset Name</th><th>Auth ID</th>
            <th>ID Number</th><th>Storage</th><th>Actions</th>
          </tr>
        </thead>
        <tbody id="assets-tbody-${safeTable}">
          <tr><td colspan="6" class="text-center text-muted">Loading...</td></tr>
        </tbody>
      </table>
    </div>

    <!-- Add Asset Modal -->
    <div class="modal fade" id="addAssetModal-${safeTable}" tabindex="-1">
      <div class="modal-dialog">
        <div class="modal-content">
          <div class="modal-header">
            <h5 class="modal-title">Add Asset to ${safeTable}</h5>
            <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
          </div>
          <div class="modal-body">
            <input type="text" class="form-control mb-2"
              id="new-asset-name-${safeTable}" placeholder="Asset name" required>
            <select class="form-select mb-2" id="new-asset-auth-id-${safeTable}" required>
              <option value="">- Select Member -</option>
            </select>
            <input type="text" class="form-control mb-2"
              id="new-asset-idnum-${safeTable}" placeholder="Identification number" required>
            <input type="text" class="form-control mb-2"
              id="new-asset-storage-${safeTable}" placeholder="Storage location (optional)">
          </div>
          <div class="modal-footer">
            <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">Cancel</button>
            <button type="button" class="btn btn-primary"
              id="save-asset-btn-${safeTable}"
              data-table="${safeTable}">Save</button>
          </div>
        </div>
      </div>
    </div>

    <!-- Edit Asset Modal -->
    <div class="modal fade" id="editAssetModal-${safeTable}" tabindex="-1">
      <div class="modal-dialog">
        <div class="modal-content">
          <div class="modal-header">
            <h5 class="modal-title">Edit Asset in ${safeTable}</h5>
            <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
          </div>
          <div class="modal-body">
            <input type="hidden" id="edit-asset-id-${safeTable}">
            <input type="text" class="form-control mb-2"
              id="edit-asset-name-${safeTable}" placeholder="Asset name" required>
            <select class="form-select mb-2" id="edit-asset-auth-id-${safeTable}" required>
              <option value="">- Select Member -</option>
            </select>
            <input type="text" class="form-control mb-2"
              id="edit-asset-idnum-${safeTable}" placeholder="Identification number" required>
            <input type="text" class="form-control mb-2"
              id="edit-asset-storage-${safeTable}" placeholder="Storage location (optional)">
          </div>
          <div class="modal-footer">
            <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">Cancel</button>
            <button type="button" class="btn btn-primary"
              id="update-asset-btn-${safeTable}"
              data-table="${safeTable}">Update</button>
          </div>
        </div>
      </div>
    </div>`;
}

// Cache of assets per table (for populating edit modal)
const assetCache = {};

async function loadAssets(tableName) {
  const resp = await apiFetch(`/api/assets/${tableName}`);
  if (!resp.ok) return;
  const assets = await resp.json();
  assetCache[tableName] = assets;
  const tbody = document.getElementById(`assets-tbody-${tableName}`);
  if (!tbody) return;
  if (assets.length === 0) {
    tbody.innerHTML = `<tr><td colspan="6" class="text-center text-muted">No assets.</td></tr>`;
    return;
  }
  tbody.innerHTML = assets
    .map(
      (a) => `
    <tr>
      <td>${a.id}</td>
      <td>${escapeHtml(a.asset_name || "")}</td>
      <td>${escapeHtml(a.auth_id || "")}</td>
      <td>${escapeHtml(a.identification_number || "")}</td>
      <td>${escapeHtml(a.storage_location || "")}</td>
      <td class="btn-action-group">
        <button class="btn btn-sm btn-outline-secondary"
          onclick="openEditAsset('${escapeHtml(tableName)}', ${a.id})">Edit</button>
        <button class="btn btn-sm btn-outline-danger"
          onclick="confirmDelete('Delete this asset?', () => deleteAsset('${escapeHtml(tableName)}', ${a.id}))">
          Delete
        </button>
      </td>
    </tr>`
    )
    .join("");

  // Populate member selectors
  const addSel = document.getElementById(`new-asset-auth-id-${tableName}`);
  const editSel = document.getElementById(`edit-asset-auth-id-${tableName}`);
  await populateMemberSelector(addSel);
  await populateMemberSelector(editSel);
}

async function populateMemberSelector(selectEl) {
  if (!selectEl || selectEl.options.length > 1) return;
  const resp = await apiFetch("/api/members");
  if (!resp.ok) return;
  const members = await resp.json();
  members.forEach((m) => {
    const opt = document.createElement("option");
    opt.value = m.auth_id;
    opt.textContent = `${m.last_name} ${m.first_name} (${m.auth_id})`;
    selectEl.appendChild(opt);
  });
}

function openEditAsset(tableName, assetId) {
  const assets = assetCache[tableName] || [];
  const a = assets.find((x) => x.id === assetId);
  if (!a) return;
  document.getElementById(`edit-asset-id-${tableName}`).value = a.id;
  document.getElementById(`edit-asset-name-${tableName}`).value = a.asset_name || "";
  document.getElementById(`edit-asset-auth-id-${tableName}`).value = a.auth_id || "";
  document.getElementById(`edit-asset-idnum-${tableName}`).value = a.identification_number || "";
  document.getElementById(`edit-asset-storage-${tableName}`).value = a.storage_location || "";
  new bootstrap.Modal(document.getElementById(`editAssetModal-${tableName}`)).show();
}

function wireAddAsset(tableName) {
  setTimeout(() => {
    const btn = document.getElementById(`save-asset-btn-${tableName}`);
    if (!btn) return;
    btn.addEventListener("click", async () => {
      const body = {
        asset_name: document.getElementById(`new-asset-name-${tableName}`)?.value.trim(),
        auth_id: document.getElementById(`new-asset-auth-id-${tableName}`)?.value,
        identification_number: document.getElementById(`new-asset-idnum-${tableName}`)?.value.trim(),
        storage_location:
          document.getElementById(`new-asset-storage-${tableName}`)?.value.trim() || null,
      };
      if (!body.asset_name || !body.auth_id || !body.identification_number) {
        showFlash("Please fill all required fields", "warning");
        return;
      }
      const resp = await apiFetch(`/api/assets/${tableName}`, { method: "POST", body });
      if (resp.ok) {
        const modalEl = document.getElementById(`addAssetModal-${tableName}`);
        bootstrap.Modal.getInstance(modalEl)?.hide();
        showFlash("Asset created.");
        loadAssets(tableName);
      } else {
        const err = await resp.json();
        showFlash(err.detail || "Failed to create asset", "danger");
      }
    });
  }, 100);
}

function wireEditAsset(tableName) {
  setTimeout(() => {
    const btn = document.getElementById(`update-asset-btn-${tableName}`);
    if (!btn) return;
    btn.addEventListener("click", async () => {
      const assetId = document.getElementById(`edit-asset-id-${tableName}`)?.value;
      const body = {
        asset_name: document.getElementById(`edit-asset-name-${tableName}`)?.value.trim() || undefined,
        auth_id: document.getElementById(`edit-asset-auth-id-${tableName}`)?.value || undefined,
        identification_number:
          document.getElementById(`edit-asset-idnum-${tableName}`)?.value.trim() || undefined,
        storage_location:
          document.getElementById(`edit-asset-storage-${tableName}`)?.value.trim() || null,
      };
      const resp = await apiFetch(`/api/assets/${tableName}/${assetId}`, { method: "PUT", body });
      if (resp.ok) {
        const modalEl = document.getElementById(`editAssetModal-${tableName}`);
        bootstrap.Modal.getInstance(modalEl)?.hide();
        showFlash("Asset updated.");
        loadAssets(tableName);
      } else {
        const err = await resp.json();
        showFlash(err.detail || "Failed to update asset", "danger");
      }
    });
  }, 100);
}

async function deleteAsset(tableName, assetId) {
  const resp = await apiFetch(`/api/assets/${tableName}/${assetId}`, { method: "DELETE" });
  if (resp.ok || resp.status === 204) {
    showFlash("Asset deleted.");
    loadAssets(tableName);
  } else {
    const err = await resp.json();
    showFlash(err.detail || "Failed to delete asset", "danger");
  }
}

async function createAssetTable() {
  const name = document.getElementById("new-table-name")?.value.trim();
  const desc = document.getElementById("new-table-desc")?.value.trim() || null;
  if (!name) return;
  const resp = await apiFetch("/api/asset-tables", {
    method: "POST",
    body: { table_name: name, description: desc },
  });
  if (resp.ok) {
    showFlash("Asset table created.");
    loadAssetTables();
  } else {
    const err = await resp.json();
    showFlash(err.detail || "Failed to create asset table", "danger");
  }
}

document.addEventListener("DOMContentLoaded", loadAssetTables);

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/\"/g, "&quot;");
}
