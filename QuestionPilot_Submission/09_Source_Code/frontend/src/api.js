// Thin client for the QuestionPilot REST API (same origin, /api/*). Sends the Cognito ID token as a Bearer token.
import { currentSession, signOut } from './auth.js';

export class ApiError extends Error {
  constructor(status, code, message, details) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

async function request(method, path, body) {
  const session = await currentSession();
  if (!session) {
    window.dispatchEvent(new Event('qp-signed-out'));
    throw new ApiError(401, 'UNAUTHENTICATED', 'Your session has expired. Please sign in again.');
  }
  let res;
  try {
    res = await fetch(`/api${path}`, {
      method,
      headers: { Authorization: `Bearer ${session.idToken}`, ...(body ? { 'Content-Type': 'application/json' } : {}) },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError(0, 'NETWORK', 'Cannot reach the server. Check your connection and try again.');
  }
  if (res.status === 401) {
    signOut();
    window.dispatchEvent(new Event('qp-signed-out'));
    throw new ApiError(401, 'UNAUTHENTICATED', 'Your session has expired. Please sign in again.');
  }
  if (res.status === 204) return null;
  const text = await res.text();
  const data = text ? JSON.parse(text) : null;
  if (!res.ok) {
    const e = data?.error || {};
    if (e.code === 'MFA_REQUIRED') { // signed in with a password only: sign out, the sign-in screen sets up the app
      signOut();
      window.dispatchEvent(new Event('qp-signed-out'));
    }
    throw new ApiError(res.status, e.code || 'ERROR', e.message || `Request failed (${res.status})`, e.details);
  }
  return data;
}

const qs = (params = {}) => {
  const s = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined && v !== '' && v !== null)).toString();
  return s ? `?${s}` : '';
};

export const api = {
  me: () => request('GET', '/me'),
  users: () => request('GET', '/users'),
  createUser: (b) => request('POST', '/users', b),
  updateUser: (id, b) => request('PATCH', `/users/${id}`, b),
  resetPassword: (id) => request('POST', `/users/${id}/reset-password`),
  resetMfa: (id) => request('POST', `/users/${id}/reset-mfa`),
  documents: () => request('GET', '/documents'),
  document: (id) => request('GET', `/documents/${id}`),
  documentUploadUrl: (b) => request('POST', '/documents/upload-url', b),
  deleteDocument: (id) => request('DELETE', `/documents/${id}`),
  updateDocument: (id, b) => request('PATCH', `/documents/${id}`, b),
  questionnaires: (p) => request('GET', `/questionnaires${qs(p)}`),
  questionnaire: (id) => request('GET', `/questionnaires/${id}`),
  questionnaireUploadUrl: (b) => request('POST', '/questionnaires/upload-url', b),
  previewQuestionnaire: (id, p) => request('POST', `/questionnaires/${id}/preview${qs(p)}`),
  startQuestionnaire: (id, b) => request('POST', `/questionnaires/${id}/start`, b),
  deleteQuestionnaire: (id) => request('DELETE', `/questionnaires/${id}`),
  questions: (id, p) => request('GET', `/questionnaires/${id}/questions${qs(p)}`),
  exportUrl: (id) => request('GET', `/questionnaires/${id}/export-url`),
  tasks: (p) => request('GET', `/tasks${qs(p)}`),
  task: (id) => request('GET', `/tasks/${id}`),
  resolveTask: (id, b) => request('POST', `/tasks/${id}/resolve`, b),
  library: (p) => request('GET', `/library${qs(p)}`),
  searchLibrary: (query) => request('POST', '/library/search', { query }),
  libraryAnswer: (id) => request('GET', `/library/${id}`),
  deleteLibraryAnswer: (id) => request('DELETE', `/library/${id}`),
  editLibraryAnswer: (id, b) => request('PUT', `/library/${id}`, b),
  libraryVersions: (id) => request('GET', `/library/${id}/versions`),
  revertLibraryAnswer: (id, versionNo) => request('POST', `/library/${id}/revert`, { version_no: versionNo }),
  dashboard: () => request('GET', '/dashboard'),
  settings: () => request('GET', '/settings'),
  saveSettings: (b) => request('PUT', '/settings', b),
};

// Uploads go straight to S3 with the pre-signed URL the API returned.
export async function uploadToS3(upload, file) {
  let res;
  try {
    res = await fetch(upload.upload_url, { method: 'PUT', headers: upload.headers || {}, body: file });
  } catch {
    throw new ApiError(0, 'NETWORK', 'The upload failed. Check your connection and try again.');
  }
  if (!res.ok) throw new ApiError(res.status, 'UPLOAD_FAILED', 'The upload was rejected. The link may have expired; try again.');
}
