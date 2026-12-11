import { useEffect, useState, useCallback } from 'react';

export const fmtDate = (s) => (s ? new Date(s).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) : '-');
export const pct = (x) => `${Math.round((x || 0) * 100)}%`;

const BADGE = {
  COMPLETED: 'green', APPROVED: 'green', AUTO_APPROVED: 'green', CURRENT: 'green', READY: 'green', HIGH: 'green', DONE: 'green', EDITED: 'blue',
  PROCESSING: 'blue', UPLOADED: 'blue', UPLOADING: 'blue', PENDING: 'blue', INGESTING: 'blue', MEDIUM: 'amber',
  IN_REVIEW: 'amber', NEEDS_REVIEW: 'amber', OPEN: 'amber', REVIEW: 'amber', LOW: 'red',
  OUTDATED: 'red', FAILED: 'red', REVALIDATE: 'red', RETIRED: 'gray', SUPERSEDED: 'gray', CANCELLED: 'gray',
  DEDUP: 'blue', DIFF: 'blue', FULL: 'amber', keep: 'green', update: 'amber', obsolete: 'red', duplicate: 'red', overlapping: 'amber', distinct: 'green',
  AUTO_UPDATE: 'blue', CREATED: 'green', BASELINE: 'gray', EDIT: 'blue', APPROVED_NEW: 'green', REVERT: 'amber', MERGE: 'blue', MERGED_INTO: 'gray', RETIRE: 'gray',
};
export const Badge = ({ value, children }) => <span className={`badge ${BADGE[value] || ''}`}>{children || String(value).replace('_', ' ')}</span>;

export const Alert = ({ kind = 'error', children }) => (children ? <div className={`alert ${kind}`} role={kind === 'error' ? 'alert' : 'status'}>{children}</div> : null);
export const Loading = () => <div className="spinner">Loading...</div>;
export const Empty = ({ children }) => <div className="empty">{children}</div>;
export const FieldError = ({ msg }) => (msg ? <div className="field-error">{msg}</div> : null);

export function Field({ label, error, hint, children }) {
  return (
    <div>
      <label>{label}</label>
      {children}
      {hint && !error && <div className="hint">{hint}</div>}
      <FieldError msg={error} />
    </div>
  );
}

// Loads data on mount (and on reload()), optionally polling while `poll(data)` is true.
export function useLoad(fn, deps = [], poll) {
  const [state, setState] = useState({ data: null, error: '', loading: true });
  const load = useCallback(async (quiet) => {
    if (!quiet) setState((s) => ({ ...s, loading: true }));
    try {
      setState({ data: await fn(), error: '', loading: false });
    } catch (e) {
      setState((s) => ({ data: quiet ? s.data : null, error: e.message, loading: false }));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  useEffect(() => { load(false); }, [load]);
  const shouldPoll = poll && state.data && poll(state.data);
  useEffect(() => {
    if (!shouldPoll) return undefined;
    const t = setInterval(() => load(true), 4000);
    return () => clearInterval(t);
  }, [shouldPoll, load]);
  return { ...state, reload: () => load(true) };
}

export function Confirm({ title, children, confirmLabel = 'Confirm', danger, onConfirm, onCancel }) {
  const [busy, setBusy] = useState(false);
  return (
    <div className="modal-bg" role="dialog" aria-modal="true" aria-label={title}>
      <div className="modal">
        <h3>{title}</h3>
        <div style={{ margin: '10px 0 20px' }}>{children}</div>
        <div className="row" style={{ justifyContent: 'flex-end' }}>
          <button className="btn" onClick={onCancel} disabled={busy}>Cancel</button>
          <button className={`btn ${danger ? 'danger' : 'primary'}`} disabled={busy} onClick={async () => { setBusy(true); try { await onConfirm(); } finally { setBusy(false); } }}>{confirmLabel}</button>
        </div>
      </div>
    </div>
  );
}

export const Sources = ({ sources }) =>
  sources?.length ? (
    <div>
      {sources.map((s, i) => (
        <div className="src" key={i}>
          <strong>{s.filename}</strong> v{s.version} <span className="hint">(match {Math.round((s.score || 0) * 100)}%)</span>
          <div>{s.snippet}</div>
        </div>
      ))}
    </div>
  ) : <div className="hint">No supporting sources.</div>;
