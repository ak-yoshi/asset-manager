/**
 * app.js - shared utilities for Asset Manager Web
 *
 * Responsibilities:
 * 1. CSRF token injection into every fetch call via apiFetch()
 * 2. Flash message auto-dismiss
 * 3. Confirm-before-delete helper
 */

"use strict";

/**
 * Read the CSRF token from the <meta name="csrf-token"> tag.
 * @returns {string}
 */
function getCsrfToken() {
  const meta = document.querySelector('meta[name="csrf-token"]');
  return meta ? meta.getAttribute("content") : "";
}

/**
 * Wrapper around fetch() that automatically injects the X-CSRF-Token header
 * and sets Content-Type: application/json for non-GET requests.
 *
 * @param {string} url
 * @param {RequestInit} options
 * @returns {Promise<Response>}
 */
async function apiFetch(url, options = {}) {
  const method = (options.method || "GET").toUpperCase();
  const headers = Object.assign({}, options.headers || {});

  if (method !== "GET" && method !== "HEAD") {
    headers["X-CSRF-Token"] = getCsrfToken();
  }
  if (options.body && typeof options.body === "object" && !(options.body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(options.body);
  }

  const response = await fetch(url, { ...options, headers });
  if (response.status === 307 || response.status === 403) {
    // Auth redirect or CSRF failure - reload to login page
    window.location.href = "/login";
    return response;
  }
  return response;
}

/**
 * Show a flash message at the top of the content area.
 *
 * @param {string} message
 * @param {"success"|"danger"|"warning"} type
 */
function showFlash(message, type = "success") {
  const container = document.createElement("div");
  container.className = `alert alert-${type} alert-dismissible fade show`;
  container.setAttribute("role", "alert");

  // Use textContent via text node to avoid executing untrusted HTML.
  const msgNode = document.createTextNode(message);
  container.appendChild(msgNode);

  // Build close button without innerHTML injection.
  const closeBtn = document.createElement("button");
  closeBtn.type = "button";
  closeBtn.className = "btn-close";
  closeBtn.setAttribute("data-bs-dismiss", "alert");
  container.appendChild(closeBtn);

  const content = document.querySelector(".container-fluid");
  if (content && content.firstChild) {
    content.insertBefore(container, content.firstChild);
  } else if (content) {
    content.appendChild(container);
  }
  // Auto-dismiss after 4 seconds
  setTimeout(() => {
    container.classList.remove("show");
    setTimeout(() => container.remove(), 300);
  }, 4000);
}

/**
 * Show a confirmation dialog. Calls onConfirm if the user clicks OK.
 *
 * @param {string} message
 * @param {Function} onConfirm
 */
function confirmDelete(message, onConfirm) {
  if (window.confirm(message)) {
    onConfirm();
  }
}

// Expose globally
window.apiFetch = apiFetch;
window.showFlash = showFlash;
window.confirmDelete = confirmDelete;
