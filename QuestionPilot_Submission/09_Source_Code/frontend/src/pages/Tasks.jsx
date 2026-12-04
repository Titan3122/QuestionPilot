import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api } from '../api.js';
import { Alert, Badge, Empty, Loading, fmtDate, useLoad } from '../components/ui.jsx';
import { useSession } from '../session.jsx';

// Screen 07.
export default function Tasks() {
  const { me } = useSession();
  const [status, setStatus] = useState('OPEN');
  const [all, setAll] = useState(false);
  const nav = useNavigate();
  const t = useLoad(() => api.tasks({ status, ...(all && me.role === 'admin' ? { assignee_id: 'all' } : {}) }), [status, all]);
  return (
    <>
      <h2>{all ? 'All tasks' : 'My tasks'}</h2>
      <div className="card">
        <div className="tabs">
          <button className={status === 'OPEN' ? 'on' : ''} onClick={() => setStatus('OPEN')}>Open</button>
          <button className={status === 'DONE' ? 'on' : ''} onClick={() => setStatus('DONE')}>Done</button>
          {me.role === 'admin' && <label style={{ margin: '0 0 0 auto', fontWeight: 400 }}><input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} /> Show everyone's tasks</label>}
        </div>
        <Alert>{t.error}</Alert>
        {t.loading ? <Loading /> : t.data?.items.length === 0 ? <Empty>{status === 'OPEN' ? 'You have no open tasks.' : 'No completed tasks yet.'}</Empty> : (
          <table>
            <thead><tr><th>Task</th><th>Type</th><th>Category</th>{all && <th>Assignee</th>}<th>Created</th></tr></thead>
            <tbody>{t.data?.items.map((x) => (
              <tr key={x.task_id} className="click" onClick={() => nav(`/tasks/${x.task_id}`)}>
                <td><Link to={`/tasks/${x.task_id}`}>{x.title}</Link></td><td><Badge value={x.type} /></td>
                <td>{x.category}</td>{all && <td>{x.assignee_name}</td>}<td>{fmtDate(x.created_at)}</td>
              </tr>
            ))}</tbody>
          </table>
        )}
      </div>
    </>
  );
}
