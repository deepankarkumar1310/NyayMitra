// Base URL of the backend. Empty string = same origin (uses the Vite dev proxy).
const BASE = import.meta.env.VITE_API_URL || "";

// A random id kept in this browser so the server only returns *this* browser's
// case history. Not a login - clearing site data starts a fresh history.
function newClientId() {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

let memoryClientId = null;
function clientId() {
  try {
    let id = localStorage.getItem("nm-client-id");
    if (!id || !/^[A-Za-z0-9_-]{16,64}$/.test(id)) {
      id = newClientId();
      localStorage.setItem("nm-client-id", id);
    }
    return id;
  } catch {
    // Storage blocked (private mode): history lasts for this tab only.
    memoryClientId = memoryClientId || newClientId();
    return memoryClientId;
  }
}

const clientHeaders = () => ({ "X-Client-Id": clientId() });

async function request(path, options = {}) {
  let res;
  try {
    res = await fetch(`${BASE}${path}`, options);
  } catch {
    throw new Error("network");
  }
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    if (res.status === 413) throw new Error("tooLarge");
    if (res.status === 429) throw new Error("rateLimited");
    const detail = typeof body.detail === "string" ? body.detail : `HTTP ${res.status}`;
    throw new Error(detail);
  }
  return body;
}

export function transcribe(blob, language) {
  const form = new FormData();
  const ext = blob.type.includes("ogg") ? "ogg" : blob.type.includes("mp4") ? "m4a" : "webm";
  form.append("audio", blob, `recording.${ext}`);
  form.append("language", language);
  return request("/api/transcribe", { method: "POST", body: form });
}

export function ask({ text, language, file }) {
  const form = new FormData();
  form.append("text", text);
  form.append("language", language);
  if (file) form.append("file", file);
  return request("/api/ask", { method: "POST", body: form, headers: clientHeaders() });
}

export const listCases = () => request("/api/cases", { headers: clientHeaders() });
export const getCase = (id) => request(`/api/cases/${id}`, { headers: clientHeaders() });

// --- Admin -------------------------------------------------------------
const adminHeaders = (token) => (token ? { "X-Admin-Token": token } : {});

export const adminStats = (token, days = 14) =>
  request(`/api/admin/stats?days=${days}`, { headers: adminHeaders(token) });
export const adminCases = (token) => request("/api/admin/cases?limit=200", { headers: adminHeaders(token) });
export const adminDeleteCase = (token, id) =>
  request(`/api/admin/cases/${id}`, { method: "DELETE", headers: adminHeaders(token) });
