import { useEffect, useState } from 'react';
import { api } from '../api.js';
import { Alert, Field, Loading, useLoad } from '../components/ui.jsx';
import { validateSettings } from '../validate.js';

const CATS = ['security', 'privacy', 'infrastructure', 'legal', 'hr', 'general'];

// Screen 13 (admin): automation thresholds, time estimates, routing.
export default function Settings() {
  const s = useLoad(api.settings);
  const [v, setV] = useState(null);
  const [errors, setErrors] = useState({});
  const [error, setError] = useState('');
  const [ok, setOk] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (s.data) setV(s.data); }, [s.data]);
  if (s.loading || !v) return <Loading />;
  const num = (k) => (e) => setV({ ...v, [k]: e.target.value === '' ? NaN : Number(e.target.value) });

  async function save(e) {
    e.preventDefault(); setOk(''); setError('');
    const er = validateSettings(v);
    setErrors(er);
    if (Object.keys(er).length) return;
    setBusy(true);
    try { setV(await api.saveSettings({ ...v, routing: Object.fromEntries(Object.entries(v.routing || {}).filter(([, x]) => x)) })); setOk('Settings saved. They apply to questionnaires started from now on.'); } catch (err) { setError(err.message); } finally { setBusy(false); }
  }

  return (
    <>
      <h2>Settings</h2>
      <form className="card" onSubmit={save} noValidate style={{ maxWidth: 720 }}>
        <Alert>{error || s.error}</Alert><Alert kind="ok">{ok}</Alert>
        <Field label="Auto-approve threshold" error={errors.auto_approve_threshold} hint="Answers with confidence at or above this value are approved without a human (0.50 to 1.00).">
          <input type="number" step="0.01" value={Number.isNaN(v.auto_approve_threshold) ? '' : v.auto_approve_threshold} onChange={num('auto_approve_threshold')} />
        </Field>
        <Field label="Library reuse similarity" error={errors.reuse_similarity} hint="A saved answer is reused when its question is at least this similar to the new one (0.80 to 0.99).">
          <input type="number" step="0.01" value={Number.isNaN(v.reuse_similarity) ? '' : v.reuse_similarity} onChange={num('reuse_similarity')} />
        </Field>
        <h3 style={{ marginTop: 20 }}>Answer library automation</h3>
        <Field label="Library auto-apply threshold" error={errors.library_auto_apply_threshold} hint="When a source document changes, re-check decisions (keep or update) and duplicate merges at or above this confidence are applied without a human. Overlapping answers get a review task only at or above it; below it they are saved as separate entries. Retiring an answer always needs a person. 0.00 to 1.00; each document can override it.">
          <input type="number" step="0.01" value={Number.isNaN(v.library_auto_apply_threshold) ? '' : v.library_auto_apply_threshold} onChange={num('library_auto_apply_threshold')} />
        </Field>
        <div className="cols2">
          <Field label="Duplicate check similarity" error={errors.dedup_similarity} hint="Saved answers whose question or answer is at least this similar are compared by the AI before a new answer is added (0.30 to 0.99). Reworded questions often score only 0.4 to 0.7, so keep this low and let the AI decide.">
            <input type="number" step="0.01" value={Number.isNaN(v.dedup_similarity) ? '' : v.dedup_similarity} onChange={num('dedup_similarity')} />
          </Field>
          <Field label="Full re-check above changed share" error={errors.full_recheck_ratio} hint="If more than this share of a document's sections changed, every answer citing it is re-checked (0.05 to 1.00).">
            <input type="number" step="0.01" value={Number.isNaN(v.full_recheck_ratio) ? '' : v.full_recheck_ratio} onChange={num('full_recheck_ratio')} />
          </Field>
        </div>
        <div className="cols2">
          <Field label="Manual minutes per question" error={errors.manual_minutes_per_question} hint="Used to estimate hours saved."><input type="number" value={Number.isNaN(v.manual_minutes_per_question) ? '' : v.manual_minutes_per_question} onChange={num('manual_minutes_per_question')} /></Field>
          <Field label="Review minutes per question" error={errors.review_minutes_per_question}><input type="number" value={Number.isNaN(v.review_minutes_per_question) ? '' : v.review_minutes_per_question} onChange={num('review_minutes_per_question')} /></Field>
        </div>
        <h3 style={{ marginTop: 20 }}>Review routing</h3>
        <div className="hint">Which expertise reviews each question category. Tasks go to the matching user with the fewest open tasks, otherwise to an admin.</div>
        <table><tbody>{CATS.map((c) => (
          <tr key={c}><td>{c}</td><td>
            <select value={v.routing?.[c] || ''} onChange={(e) => setV({ ...v, routing: { ...v.routing, [c]: e.target.value } })}>
              <option value="">General reviewer (admin)</option>
              {['security', 'privacy', 'infrastructure', 'legal', 'hr'].map((x) => <option key={x}>{x}</option>)}
            </select></td></tr>
        ))}</tbody></table>
        <button className="btn primary" style={{ marginTop: 16 }} disabled={busy}>{busy ? 'Saving...' : 'Save settings'}</button>
      </form>
    </>
  );
}
