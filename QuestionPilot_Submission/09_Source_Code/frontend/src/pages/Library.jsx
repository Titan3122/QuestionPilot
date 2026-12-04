import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { api } from '../api.js';
import { Alert, Badge, Confirm, Empty, Loading, Sources, fmtDate, useLoad } from '../components/ui.jsx';
import { useSession } from '../session.jsx';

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
  const list = useLoad(() => api.library({ status, q: query, limit: 100 }), [status, query]);

  async function search(e) {
    e.preventDefault();
    setError('');
    if (q.trim().length < 3) { setSemantic(null); return setQuery(q.trim()); }
    try { setSemantic((await api.searchLibrary(q.trim())).items); } catch (err) { setError(err.message); }
  }
  const rows = semantic || list.data?.items || [];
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
              <tr key={a.answer_id} className="click" onClick={() => setOpen(open?.answer_id === a.answer_id ? null : a)}>
                <td>{a.question_text}{open?.answer_id === a.answer_id && (
                  <div onClick={(e) => e.stopPropagation()} style={{ marginTop: 10 }}>
                    <div className="answer-box">{a.answer_text}</div>
                    {a.outdated_reason && <Alert kind="warn">{a.outdated_reason}</Alert>}
                    <h3 style={{ marginTop: 10 }}>Sources</h3><Sources sources={a.sources} />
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
