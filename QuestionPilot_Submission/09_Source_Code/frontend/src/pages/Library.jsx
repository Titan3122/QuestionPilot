import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { api } from '../api.js';
import { Alert, Badge, Confirm, Empty, Field, Loading, Sources, fmtDate, useLoad } from '../components/ui.jsx';
import { validateAnswer } from '../validate.js';
import { useSession } from '../session.jsx';

const CHANGE_LABEL = {
  BASELINE: 'Existing entry', CREATED: 'Created', AUTO_UPDATE: 'Updated automatically', EDIT: 'Edited', APPROVED_NEW: 'New answer approved',
  REVERT: 'Reverted', MERGE: 'Merged duplicate', MERGED_INTO: 'Merged into another entry', RETIRE: 'Retired',
};

// Version history of one entry with revert (F-49).
function History({ answer, onChanged }) {
  const v = useLoad(() => api.libraryVersions(answer.answer_id), [answer.answer_id]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function revert(no) {
    setBusy(true); setError('');
    try { await api.revertLibraryAnswer(answer.answer_id, no); onChanged(); } catch (e) { setError(e.message); } finally { setBusy(false); }
  }
  if (v.loading) return <Loading />;
  const items = v.data?.items || [];
  return (
    <div style={{ marginTop: 10 }}>
      <Alert>{error || v.error}</Alert>
      {items.length === 0 ? <Empty>No history yet.</Empty> : (
        <table>
          <thead><tr><th>#</th><th>Change</th><th>Answer after the change</th><th>By</th><th /></tr></thead>
          <tbody>{items.map((x, i) => (
            <tr key={x.version_no}>
              <td>{x.version_no}</td>
              <td><Badge value={x.change_type}>{CHANGE_LABEL[x.change_type] || x.change_type}</Badge>
                {x.confidence != null && <div className="hint">{Math.round(x.confidence * 100)}% confidence</div>}</td>
              <td>{x.answer_text}{x.old_answer_text && x.old_answer_text !== x.answer_text && <div className="hint">Before: {x.old_answer_text}</div>}
                {x.reason && <div className="hint">Why: {x.reason}</div>}</td>
              <td>{x.applied_by === 'auto' ? 'Automatic' : x.applied_by}<div className="hint">{fmtDate(x.created_at)}{x.model_id ? ` · ${x.model_id}` : ''}</div></td>
              <td>{i > 0 && <button className="btn small" disabled={busy} onClick={() => revert(x.version_no)}>Revert to this</button>}</td>
            </tr>
          ))}</tbody>
        </table>
      )}
    </div>
  );
}

// Screen 10.
export default function Library() {
  const { me } = useSession();
  const [params, setParams] = useSearchParams();
  const status = params.get('status') || '';
  const [q, setQ] = useState('');
  const [query, setQuery] = useState('');
  const [semantic, setSemantic] = useState(null);
  const [open, setOpen] = useState(null);
  const [del, setDel] = useState(null);
  const [error, setError] = useState('');
  const [panel, setPanel] = useState('');
  const [edit, setEdit] = useState('');
  const [editError, setEditError] = useState('');
  const list = useLoad(() => api.library({ status, q: query, limit: 100 }), [status, query]);

  async function search(e) {
    e.preventDefault();
    setError('');
    if (q.trim().length < 3) { setSemantic(null); return setQuery(q.trim()); }
    try { setSemantic((await api.searchLibrary(q.trim())).items); } catch (err) { setError(err.message); }
  }
  const rows = semantic || list.data?.items || [];
  async function refresh(id) {
    const fresh = await api.libraryAnswer(id);
    setOpen(fresh); setSemantic(null); list.reload();
  }
  async function saveEdit() {
    const msg = validateAnswer(edit);
    setEditError(msg);
    if (msg) return;
    try { await api.editLibraryAnswer(open.answer_id, { answer_text: edit.trim() }); setPanel(''); await refresh(open.answer_id); } catch (e) { setEditError(e.message); }
  }
  return (
    <>
      <h2>Answer library</h2>
      <div className="card">
        <form className="row" onSubmit={search} role="search">
          <input style={{ flex: 1, minWidth: 220 }} value={q} onChange={(e) => { setQ(e.target.value); if (!e.target.value) { setSemantic(null); setQuery(''); } }} placeholder="Search by meaning, e.g. how long do you keep logs" aria-label="Search the library" maxLength={500} />
          <button className="btn primary">Search</button>
          <select style={{ width: 160 }} aria-label="Status" value={status} onChange={(e) => { setSemantic(null); setParams(e.target.value ? { status: e.target.value } : {}); }}>
            <option value="">All statuses</option>
            {['CURRENT', 'OUTDATED', 'RETIRED'].map((s) => <option key={s}>{s}</option>)}
          </select>
        </form>
      </div>
      <Alert>{error || list.error}</Alert>
      <div className="card">
        {list.loading ? <Loading /> : rows.length === 0 ? <Empty>No saved answers match.</Empty> : (
          <table>
            <thead><tr><th>Question</th><th>Category</th><th>Status</th><th>Used</th><th>Approved</th><th /></tr></thead>
            <tbody>{rows.map((a) => (
              <tr key={a.answer_id} className="click" onClick={() => { setPanel(''); setOpen(open?.answer_id === a.answer_id ? null : a); }}>
                <td>{a.question_text}{open?.answer_id === a.answer_id && (
                  <div onClick={(e) => e.stopPropagation()} style={{ marginTop: 10 }}>
                    <div className="answer-box">{open.answer_text || a.answer_text}</div>
                    {a.outdated_reason && <Alert kind="warn">{a.outdated_reason}</Alert>}
                    <h3 style={{ marginTop: 10 }}>Sources</h3><Sources sources={open.sources || a.sources} />
                    <div className="row" style={{ marginTop: 10 }}>
                      <button className="btn small" onClick={() => { setEdit(open.answer_text || a.answer_text); setEditError(''); setPanel(panel === 'edit' ? '' : 'edit'); }}>Edit</button>
                      <button className="btn small" onClick={() => setPanel(panel === 'history' ? '' : 'history')}>History</button>
                    </div>
                    {panel === 'edit' && (
                      <div style={{ marginTop: 10 }}>
                        <Field label="Answer" error={editError} hint="Saved as a new version; you can revert it from History."><textarea value={edit} onChange={(e) => setEdit(e.target.value)} maxLength={4100} /></Field>
                        <div className="row" style={{ marginTop: 8 }}><button className="btn primary small" onClick={saveEdit}>Save</button><button className="btn small" onClick={() => setPanel('')}>Cancel</button></div>
                      </div>
                    )}
                    {panel === 'history' && <History key={open.approved_at} answer={a} onChanged={() => refresh(a.answer_id)} />}
                  </div>)}</td>
                <td>{a.category}</td><td><Badge value={a.status} /></td><td>{a.use_count}</td>
                <td>{a.approved_by}<div className="hint">{fmtDate(a.approved_at)}</div></td>
                <td>{me.role === 'admin' && <button className="btn small danger" onClick={(e) => { e.stopPropagation(); setDel(a); }}>Delete</button>}</td>
              </tr>
            ))}</tbody>
          </table>
        )}
      </div>
      {del && (
        <Confirm title="Delete this saved answer?" danger confirmLabel="Delete" onCancel={() => setDel(null)}
          onConfirm={async () => { try { await api.deleteLibraryAnswer(del.answer_id); setDel(null); setSemantic(null); list.reload(); } catch (e) { setError(e.message); setDel(null); } }}>
          “{del.question_text}” will no longer be reused for new questionnaires.
        </Confirm>
      )}
    </>
  );
}
