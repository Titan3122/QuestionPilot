import { Link, useNavigate } from 'react-router-dom';
import { useState } from 'react';
import { api } from '../api.js';
import { Alert, Badge, Empty, Loading, fmtDate, useLoad } from '../components/ui.jsx';

// Screen 04.
export default function Questionnaires() {
  const [status, setStatus] = useState('');
  const nav = useNavigate();
  const q = useLoad(() => api.questionnaires({ status }), [status], (d) => d.items.some((i) => i.status === 'PROCESSING'));
  return (
    <>
      <div className="row spread"><h2>Questionnaires</h2><Link className="btn primary" to="/questionnaires/new">New questionnaire</Link></div>
      <div className="card">
        <div className="row" style={{ marginBottom: 12 }}>
          <label htmlFor="st" style={{ margin: 0 }}>Status</label>
          <select id="st" style={{ width: 200 }} value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All</option>
            {['PROCESSING', 'IN_REVIEW', 'COMPLETED', 'FAILED'].map((s) => <option key={s}>{s}</option>)}
          </select>
        </div>
        <Alert>{q.error}</Alert>
        {q.loading ? <Loading /> : q.data?.items.length === 0 ? <Empty>No questionnaires yet.</Empty> : (
          <table>
            <thead><tr><th>Name</th><th>Customer</th><th>Status</th><th>Progress</th><th>Created</th></tr></thead>
            <tbody>{q.data?.items.map((i) => (
              <tr key={i.questionnaire_id} className="click" onClick={() => nav(`/questionnaires/${i.questionnaire_id}`)}>
                <td><Link to={`/questionnaires/${i.questionnaire_id}`}>{i.name}</Link></td>
                <td>{i.customer || '-'}</td><td><Badge value={i.status} /></td>
                <td>{i.answered || 0} / {i.total_questions || 0}</td><td>{fmtDate(i.created_at)}</td>
              </tr>
            ))}</tbody>
          </table>
        )}
      </div>
    </>
  );
}
