// Client-side input validation. The server validates again (never trust the browser); these checks give instant feedback.
// Limits mirror backend/src/common/config.py.
export const LIMITS = { docBytes: 20 * 1024 * 1024, xlsxBytes: 5 * 1024 * 1024 };
export const DOC_EXT = ['pdf', 'docx', 'txt', 'md'];
const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

export const ext = (name) => (name.split('.').pop() || '').toLowerCase();

export function validateDocument(file) {
  if (!file) return 'Choose a file.';
  if (!DOC_EXT.includes(ext(file.name))) return `Unsupported type. Use ${DOC_EXT.join(', ').toUpperCase()}.`;
  if (file.size === 0) return 'The file is empty.';
  if (file.size > LIMITS.docBytes) return 'The file is larger than 20 MB.';
  return '';
}

export function validateQuestionnaireFile(file) {
  if (!file) return 'Choose a file.';
  if (ext(file.name) !== 'xlsx') return 'Only .xlsx workbooks are supported.';
  if (file.size === 0) return 'The file is empty.';
  if (file.size > LIMITS.xlsxBytes) return 'The file is larger than 5 MB.';
  return '';
}

export function validateUser({ email, name, role }) {
  const e = {};
  if (!EMAIL.test(email || '')) e.email = 'Enter a valid email address.';
  const n = (name || '').trim();
  if (n.length < 2 || n.length > 80) e.name = 'Name must be 2-80 characters.';
  if (!['admin', 'user'].includes(role)) e.role = 'Choose a role.';
  return e;
}

export function validatePassword(pw, confirm) {
  if (!pw || pw.length < 12) return 'Use at least 12 characters.';
  if (!/[a-z]/.test(pw) || !/[A-Z]/.test(pw) || !/\d/.test(pw) || !/[^A-Za-z0-9]/.test(pw))
    return 'Include upper and lower case letters, a number and a symbol.';
  if (confirm !== undefined && pw !== confirm) return 'The passwords do not match.';
  return '';
}

export function validateAnswer(text) {
  const t = (text || '').trim();
  if (t.length < 3) return 'The answer must be at least 3 characters.';
  if (t.length > 4000) return 'The answer must be at most 4000 characters.';
  return '';
}

export function validateSettings(s) {
  const e = {};
  const inr = (v, lo, hi) => typeof v === 'number' && !Number.isNaN(v) && v >= lo && v <= hi;
  if (!inr(s.auto_approve_threshold, 0.5, 1)) e.auto_approve_threshold = 'Between 0.50 and 1.00.';
  if (!inr(s.reuse_similarity, 0.8, 0.99)) e.reuse_similarity = 'Between 0.80 and 0.99.';
  if (!inr(s.manual_minutes_per_question, 1, 240)) e.manual_minutes_per_question = 'Between 1 and 240.';
  if (!inr(s.review_minutes_per_question, 1, 240)) e.review_minutes_per_question = 'Between 1 and 240.';
  if (s.library_auto_apply_threshold !== undefined && !inr(s.library_auto_apply_threshold, 0, 1)) e.library_auto_apply_threshold = 'Between 0.00 and 1.00.';
  if (s.dedup_similarity !== undefined && !inr(s.dedup_similarity, 0.3, 0.99)) e.dedup_similarity = 'Between 0.30 and 0.99.';
  if (s.full_recheck_ratio !== undefined && !inr(s.full_recheck_ratio, 0.05, 1)) e.full_recheck_ratio = 'Between 0.05 and 1.00.';
  return e;
}
