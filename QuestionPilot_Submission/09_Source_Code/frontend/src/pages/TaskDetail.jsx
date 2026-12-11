import { useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { api } from '../api.js';
import { Alert, Badge, Field, Loading, Sources, useLoad } from '../components/ui.jsx';
import { validateAnswer } from '../validate.js';
import { useSession } from '../session.jsx';

// Screens 08 (review a draft answer), 09 (re-validate an outdated library answer) and 14 (possible duplicate).

const DECISION = { keep: 'Keep the saved answer', update: 'Update the answer', obsolete: 'Retire the answer' };
export default function TaskDetail() {
  const { id } = useParams();
  const nav = useNavigate();
  const { me } = useSession();
  const t = useLoad(() => api.task(id), [id]);
  const users = useLoad(() => (me.role === 'admin' ? api.users() : Promise.resolve({ items: [] })), [me.role]);
  const [text, setText] = useState(null);
  const [mode, setMode] = useState('view'); // view | edit | reassign
  const [assignee, setAssignee] = useState('');
  const [fieldError, setFieldError] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  if (t.loading) return <Loading />;
  if (t.error) return <Alert>{t.error}</Alert>;
  const d = t.data;
  const revalidate = d.type === 'REVALIDATE';
  const dedup = d.type === 'DEDUP';
  const open = d.status === 'OPEN';

  async function resolve(body) {
    setBusy(true); setError('');
    try { await api.resolveTask(id, body); nav('/tasks'); } catch (e) { setError(e.message); setBusy(false); }
  }
  function submitEdit() {
    const msg = validateAnswer(text ?? (revalidate ? d.new_draft || d.draft_answer : d.draft_answer));
    setFieldError(msg);
    if (!msg) resolve({ action: 'EDIT', answer: (text ?? '').trim() });
  }

  const draft = revalidate ? d.new_draft : d.draft_answer;
  return (
    <>
      <h2>{revalidate ? 'Re-validate' : dedup ? 'Possible duplicate' : 'Review'}: {d.question || d.title} <Badge value={d.type} /></h2>
      <Alert>{error}</Alert>
      {!open && <Alert kind="info">This task is already done ({d.resolution || 'resolved'}).</Alert>}
      {revalidate && <Alert>{d.outdated_reason || 'A source document changed. This answer may be wrong.'}</Alert>}
      {revalidate && d.proposal_decision && (
        <div className="card">
          <h3>AI re-check: <Badge value={d.proposal_decision}>{DECISION[d.proposal_decision]}</Badge>{' '}
            <Badge value={d.confidence >= 0.8 ? 'HIGH' : d.confidence >= 0.5 ? 'MEDIUM' : 'LOW'}>{Math.round((d.confidence || 0) * 100)}% confidence</Badge>
            {d.recheck_mode && <> <Badge value={d.recheck_mode}>{d.recheck_mode === 'DIFF' ? 'changed section only' : 'full re-check'}</Badge></>}</h3>
          <div>{d.proposal_reason}</div>
          {d.proposal_quote && <div className="hint" style={{ marginTop: 6 }}>Source: “{d.proposal_quote}”</div>}
          <div className="hint" style={{ marginTop: 6 }}>
            {d.proposal_decision === 'obsolete' ? 'Retiring an answer always needs a person.' : `Below the auto-apply threshold of ${Math.round((d.threshold ?? 0.8) * 100)}%, so a person decides.`}
          </div>
        </div>
      )}

      {dedup ? (
        <div className="cols2">
          <div className="card" style={{ borderColor: 'var(--green)' }}>
            <h3>{d.member_answer_id ? 'Entry proposed for merging' : 'New answer'}</h3>
            <div className="hint">{d.question}</div>
            <div className="answer-box">{d.draft_answer}</div>
            <div className="hint" style={{ marginTop: 8 }}>{d.member_answer_id ? 'Found by the library clean-up job.' : 'Not saved to the library yet. The questionnaire itself already has this answer.'}</div>
          </div>
          <div className="card">
            <h3>Similar saved answers</h3>
            {(d.candidates || []).map((c) => (
              <div key={c.answer_id} style={{ borderTop: '1px solid var(--line)', paddingTop: 10, marginTop: 10 }}>
                <div className="hint">{c.question_text}</div>
                <div className="answer-box">{c.answer_text}</div>
                <div className="row" style={{ marginTop: 6 }}>
                  <Badge value={c.classification} /> <span className="hint">{Math.round(c.similarity * 100)}% similar · {Math.round(c.confidence * 100)}% confidence · {c.reason}</span>
                </div>
                {open && mode === 'view' && (
                  <div className="row" style={{ marginTop: 6 }}>
                    <button className="btn small primary" disabled={busy} onClick={() => resolve({ action: 'MERGE', target_id: c.answer_id, use_new_text: true })}>Merge, use new wording</button>
                    <button className="btn small" disabled={busy} onClick={() => resolve({ action: 'MERGE', target_id: c.answer_id, use_new_text: false })}>Merge, keep this wording</button>
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      ) : revalidate ? (
        <div className="cols2">
          <div className="card"><h3>Current library answer</h3><div className="answer-box">{d.draft_answer}</div><h3 style={{ marginTop: 12 }}>Based on</h3><Sources sources={d.sources} /></div>
          <div className="card" style={{ borderColor: 'var(--green)' }}>
            <h3 style={{ color: 'var(--green)' }}>Suggested new answer</h3>
            {draft ? <div className="answer-box">{draft}</div> : <Alert kind="warn">The new document version does not clearly cover this question. Edit the answer, keep the old one, or retire it.</Alert>}
            <h3 style={{ marginTop: 12 }}>Based on</h3><Sources sources={d.new_sources} />
          </div>
        </div>
      ) : (
        <div className="cols2">
          <div className="card">
            <h3>AI draft <Badge value={d.confidence >= 0.8 ? 'HIGH' : d.confidence >= 0.5 ? 'MEDIUM' : 'LOW'}>{Math.round((d.confidence || 0) * 100)}% confidence</Badge></h3>
            <div className="answer-box">{d.draft_answer || 'The documents do not contain enough information to answer this question.'}</div>
          </div>
          <div className="card"><h3>Sources</h3><Sources sources={d.sources} /></div>
        </div>
      )}

      {open && mode === 'view' && (
        <div className="row">
          {dedup ? (
            <>
              <button className="btn" disabled={busy} onClick={() => resolve({ action: 'KEEP_BOTH' })}>{d.member_answer_id ? 'Not a duplicate, keep both' : 'Not a duplicate, save as new'}</button>
              <button className="btn danger" disabled={busy} onClick={() => resolve({ action: 'DISCARD' })}>{d.member_answer_id ? 'Retire this entry' : 'Discard the new answer'}</button>
            </>
          ) : revalidate ? (
            <>
              <button className="btn primary" disabled={busy || !draft} onClick={() => resolve({ action: 'APPROVE_NEW' })}>Approve new</button>
              <button className="btn" disabled={busy} onClick={() => resolve({ action: 'KEEP_OLD' })}>Keep old</button>
              <button className="btn" disabled={busy} onClick={() => { setText(draft || d.draft_answer); setMode('edit'); }}>Edit</button>
              <button className="btn danger" disabled={busy} onClick={() => resolve({ action: 'RETIRE' })}>Retire</button>
            </>
          ) : (
            <>
              <button className="btn primary" disabled={busy || !d.draft_answer} onClick={() => resolve({ action: 'APPROVE' })}>Approve</button>
              <button className="btn" disabled={busy} onClick={() => { setText(d.draft_answer || ''); setMode('edit'); }}>Edit answer</button>
            </>
          )}
          <button className="btn" disabled={busy} onClick={() => setMode('reassign')}>Reassign</button>
        </div>
      )}

      {open && mode === 'edit' && (
        <div className="card">
          <Field label="Your answer" error={fieldError} hint="3 to 4000 characters. It is saved to the answer library for future questionnaires.">
            <textarea value={text} onChange={(e) => setText(e.target.value)} maxLength={4100} />
          </Field>
          <div className="row" style={{ marginTop: 12 }}>
            <button className="btn primary" disabled={busy} onClick={submitEdit}>Save answer</button>
            <button className="btn" onClick={() => { setMode('view'); setFieldError(''); }}>Cancel</button>
          </div>
        </div>
      )}

      {open && mode === 'reassign' && (
        <div className="card">
          <Field label="Reassign to">
            <select value={assignee} onChange={(e) => setAssignee(e.target.value)}>
              <option value="">Choose a person</option>
              {(users.data?.items || []).filter((u) => u.active).map((u) => <option key={u.user_id} value={u.user_id}>{u.name} ({u.role})</option>)}
            </select>
          </Field>
          {me.role !== 'admin' && <div className="hint">Ask an administrator to reassign this task.</div>}
          <div className="row" style={{ marginTop: 12 }}>
            <button className="btn primary" disabled={busy || !assignee} onClick={() => resolve({ action: 'REASSIGN', assignee_id: assignee })}>Reassign</button>
            <button className="btn" onClick={() => setMode('view')}>Cancel</button>
          </div>
        </div>
      )}
    </>
  );
}
