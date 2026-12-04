import { Fragment, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { api } from '../api.js';
import { Alert, Badge, Confirm, Empty, Loading, Sources, fmtDate, useLoad } from '../components/ui.jsx';

// Screen 06: progress, questions with confidence, export.
export default function QuestionnaireDetail() {
  const { id } = useParams();
  const nav = useNavigate();
  const [filter, setFilter] = useState('');
  const [open, setOpen] = useState(null);
  const [error, setError] = useState('');
  const [confirmDelete, setConfirmDelete] = useState(false);
  const q = useLoad(() => api.questionnaire(id), [id], (d) => d.status === 'PROCESSING');
  const qs = useLoad(() => api.questions(id, { status: filter, limit: 200 }), [id, filter, q.data?.answered], () => q.data?.status === 'PROCESSING');

  async function download() {
    setError('');
    try { window.location.href = (await api.exportUrl(id)).url; } catch (e) { setError(e.message); }
  }

  async function restart() {
    setError('');
    try { await api.startQuestionnaire(id, {}); q.reload(); } catch (e) { setError(e.message); }
  }

  if (q.loading) return <Loading />;
  if (q.error) return <Alert>{q.error}</Alert>;
  const d = q.data;
  const total = d.total_questions || 0;
  const done = d.answered || 0;
  return (
    <>
      <div className="row spread">
        <h2>{d.name} <Badge value={d.status} /></h2>
        <div className="row">
          {d.status === 'FAILED' && <button className="btn primary" onClick={restart}>Restart</button>}
          {d.status === 'COMPLETED' && <button className="btn primary" onClick={download}>Download answered file</button>}
          <button className="btn danger" onClick={() => setConfirmDelete(true)}>Delete</button>
        </div>
      </div>
      <Alert>{error}</Alert>
      {d.status === 'FAILED' && <Alert>Processing failed: {d.error || 'unknown error'}. Choose Restart to try again; answers that were already finished are kept.</Alert>}
      {d.status === 'IN_REVIEW' && <Alert kind="warn">Some answers need a human review. The answered file is created when all reviews are done. <Link to="/tasks">Open my tasks</Link></Alert>}
      <div className="card">
        <div className="row spread"><span>{done} of {total} answered</span><span className="hint">Customer: {d.customer || '-'} | Created {fmtDate(d.created_at)}</span></div>
        <div className="bar" style={{ margin: '10px 0' }}><div style={{ width: `${total ? (done / total) * 100 : 0}%` }} /></div>
        <div className="row hint">
          <span>Auto-approved: <strong>{d.auto_approved || 0}</strong></span><span>Needs review: <strong>{d.needs_review || 0}</strong></span>
          <span>Reviewed: <strong>{d.reviewed || 0}</strong></span><span>Hours saved: <strong>{(d.hours_saved || 0).toFixed(1)}</strong></span>
        </div>
      </div>
      <div className="card">
        <div className="tabs">
          {[['', 'All'], ['AUTO_APPROVED', 'Auto-approved'], ['NEEDS_REVIEW', 'Needs review'], ['APPROVED', 'Approved'], ['EDITED', 'Edited']].map(([v, l]) => (
            <button key={v} className={filter === v ? 'on' : ''} onClick={() => setFilter(v)}>{l}</button>
          ))}
        </div>
        {qs.loading ? <Loading /> : qs.data?.items.length === 0 ? <Empty>No questions in this view.</Empty> : (
          <table>
            <thead><tr><th>#</th><th>Question</th><th>Confidence</th><th>Status</th></tr></thead>
            <tbody>{qs.data?.items.map((x) => (
              <Fragment key={x.row}>
                <tr className="click" onClick={() => setOpen(open === x.row ? null : x.row)}>
                  <td>{x.row}</td><td>{x.text}</td>
                  <td>{x.confidence_level ? <Badge value={x.confidence_level}>{x.confidence_level} {Math.round((x.confidence || 0) * 100)}%</Badge> : '-'}</td>
                  <td><Badge value={x.status} /></td>
                </tr>
                {open === x.row && (
                  <tr><td /><td colSpan={3}>
                    <div className="answer-box">{x.answer || 'No answer yet.'}</div>
                    <h3 style={{ marginTop: 12 }}>Sources</h3><Sources sources={x.sources} />
                    <div className="hint">{x.origin === 'LIBRARY' ? 'Reused from the answer library.' : ''}{x.reviewed_by ? ` Reviewed by ${x.reviewed_by}.` : ''}</div>
                  </td></tr>
                )}
              </Fragment>
            ))}</tbody>
          </table>
        )}
      </div>
      {confirmDelete && (
        <Confirm title="Delete questionnaire?" danger confirmLabel="Delete" onCancel={() => setConfirmDelete(false)}
          onConfirm={async () => { try { await api.deleteQuestionnaire(id); nav('/questionnaires'); } catch (e) { setError(e.message); setConfirmDelete(false); } }}>
          This removes the questionnaire, its answers and the exported file. Answers already saved in the library are kept.
        </Confirm>
      )}
    </>
  );
}
