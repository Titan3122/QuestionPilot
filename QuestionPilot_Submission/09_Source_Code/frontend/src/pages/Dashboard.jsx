import { Link } from 'react-router-dom';
import { api } from '../api.js';
import { Alert, Badge, Loading, pct, useLoad } from '../components/ui.jsx';
import { useSession } from '../session.jsx';

// Screen 03.
export default function Dashboard() {
  const { me } = useSession();
  const d = useLoad(api.dashboard);
  const recent = useLoad(() => api.questionnaires());
  if (d.loading) return <Loading />;
  if (d.error) return <Alert>{d.error}</Alert>;
  const x = d.data;
  const trend = x.trend || [];
  const max = Math.max(1, ...trend.map((t) => t.questions));
  const list = (recent.data?.items || []).slice(0, 5);
  return (
    <>
      <h2>Dashboard</h2>
      <div className="grid4">
        <div className="card stat"><div className="label">Questionnaires</div><div className="value" style={{ color: 'var(--blue)' }}>{x.questionnaires_total}</div></div>
        <div className="card stat"><div className="label">Answers auto-approved</div><div className="value" style={{ color: 'var(--green)' }}>{pct(x.automation_rate)}</div></div>
        <div className="card stat"><div className="label">Hours saved</div><div className="value" style={{ color: 'var(--purple)' }}>{(x.hours_saved_total || 0).toFixed(1)}</div></div>
        <div className="card stat"><div className="label">Open tasks</div><div className="value" style={{ color: 'var(--amber)' }}>{x.open_tasks}</div></div>
      </div>
      <div className="grid2">
        <div className="card">
          <h3>Answers per day (last 30 days)</h3>
          {trend.length === 0 ? <div className="empty">No activity yet. Upload a questionnaire to get started.</div> : (
            <div className="chart" role="img" aria-label="Answers per day">
              {trend.map((t) => <div key={t.date} style={{ height: `${(t.questions / max) * 100}%` }} title={`${t.date}: ${t.questions} answers`} />)}
            </div>
          )}
        </div>
        <div className="card">
          <h3>Attention needed</h3>
          <div className="row" style={{ flexDirection: 'column', alignItems: 'flex-start', gap: 10 }}>
            {/* Outdated answers are the administrator's overview; a user gets them as REVALIDATE tasks under open tasks. */}
            {me.role === 'admin' && <Link to="/library?status=OUTDATED"><Badge value="OUTDATED">{x.outdated_answers} outdated answers</Badge></Link>}
            <Link to="/tasks"><Badge value="OPEN">{x.open_tasks} open tasks</Badge></Link>
            <span className="hint">Library: {x.library_size} saved answers</span>
          </div>
        </div>
      </div>
      <div className="card">
        <div className="row spread"><h3>Recent questionnaires</h3><Link to="/questionnaires">View all</Link></div>
        {list.length === 0 ? <div className="empty">Nothing here yet.</div> : (
          <table><tbody>{list.map((q) => (
            <tr key={q.questionnaire_id}>
              <td><Link to={`/questionnaires/${q.questionnaire_id}`}>{q.name}</Link></td>
              <td><Badge value={q.status} /></td>
              <td>{q.answered || 0} / {q.total_questions || 0} answered</td>
            </tr>
          ))}</tbody></table>
        )}
      </div>
    </>
  );
}
