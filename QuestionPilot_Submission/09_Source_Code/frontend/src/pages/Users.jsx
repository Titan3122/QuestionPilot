import { useState } from 'react';
import { api } from '../api.js';
import { Alert, Badge, Confirm, Field, Loading, useLoad } from '../components/ui.jsx';
import { validateUser } from '../validate.js';
import { useSession } from '../session.jsx';

const EXP = ['security', 'privacy', 'infrastructure', 'legal', 'hr'];

// Screen 12 (admin): create users, set role and expertise, disable, reset password.
export default function Users() {
  const { me } = useSession();
  const users = useLoad(api.users);
  const [form, setForm] = useState(null); // null | {mode:'new'|'edit', ...}
  const [errors, setErrors] = useState({});
  const [error, setError] = useState('');
  const [secret, setSecret] = useState(null);
  const [reset, setReset] = useState(null);
  const [resetMfa, setResetMfa] = useState(null);
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);

  const blank = { mode: 'new', email: '', name: '', role: 'user', expertise: [] };
  const toggle = (x) => setForm({ ...form, expertise: form.expertise.includes(x) ? form.expertise.filter((e) => e !== x) : [...form.expertise, x] });

  async function save(e) {
    e.preventDefault();
    const v = form.mode === 'new' ? validateUser(form) : validateUser({ ...form, email: form.email });
    setErrors(v);
    if (Object.keys(v).length) return;
    setBusy(true); setError('');
    try {
      if (form.mode === 'new') {
        const r = await api.createUser({ email: form.email.trim(), name: form.name.trim(), role: form.role, expertise: form.expertise });
        setSecret({ email: r.email, password: r.temporary_password });
      } else {
        await api.updateUser(form.user_id, { name: form.name.trim(), role: form.role, expertise: form.expertise });
      }
      setForm(null); users.reload();
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  }

  async function setActive(u, active) {
    setError('');
    try { await api.updateUser(u.user_id, { active }); users.reload(); } catch (e) { setError(e.message); }
  }

  return (
    <>
      <div className="row spread"><h2>Users</h2><button className="btn primary" onClick={() => { setForm(blank); setErrors({}); setError(''); }}>Add user</button></div>
      <Alert>{error && !form ? error : ''}</Alert>
      {secret && (
        <Alert kind="ok">
          Account created for <strong>{secret.email}</strong>. Temporary password (shown once): <span className="mono">{secret.password}</span>. Send it to the user; they must change it at first sign-in.
          {' '}<button className="btn small" onClick={() => setSecret(null)}>Dismiss</button>
        </Alert>
      )}
      {notice && (
        <Alert kind="ok">{notice} <button className="btn small" onClick={() => setNotice('')}>Dismiss</button></Alert>
      )}
      <div className="card">
        {users.loading ? <Loading /> : (
          <table>
            <thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Expertise</th><th>Status</th><th /></tr></thead>
            <tbody>{users.data?.items.map((u) => (
              <tr key={u.user_id}>
                <td>{u.name}</td><td>{u.email}</td><td><Badge value={u.role === 'admin' ? 'REVIEW' : 'READY'}>{u.role}</Badge></td>
                <td>{(u.expertise || []).join(', ') || '-'}</td><td>{u.active ? <Badge value="READY">Active</Badge> : <Badge value="RETIRED">Disabled</Badge>}</td>
                <td className="row">
                  <button className="btn small" onClick={() => { setForm({ mode: 'edit', ...u }); setErrors({}); setError(''); }}>Edit</button>
                  <button className="btn small" onClick={() => setReset(u)}>Reset password</button>
                  <button className="btn small" onClick={() => setResetMfa(u)}>Reset two-step</button>
                  {u.user_id !== me.user_id && <button className="btn small" onClick={() => setActive(u, !u.active)}>{u.active ? 'Disable' : 'Enable'}</button>}
                </td>
              </tr>
            ))}</tbody>
          </table>
        )}
      </div>
      {form && (
        <div className="modal-bg" role="dialog" aria-modal="true" aria-label="User form">
          <form className="modal" onSubmit={save} noValidate>
            <h3>{form.mode === 'new' ? 'Add user' : 'Edit user'}</h3>
            <Alert>{error}</Alert>
            <Field label="Email" error={errors.email}><input type="email" value={form.email} disabled={form.mode === 'edit'} onChange={(e) => setForm({ ...form, email: e.target.value })} /></Field>
            <Field label="Full name" error={errors.name}><input value={form.name} maxLength={80} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
            <Field label="Role" error={errors.role}><select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}><option value="user">user</option><option value="admin">admin</option></select></Field>
            <label>Expertise (used to route review tasks)</label>
            <div className="row">{EXP.map((x) => <label key={x} style={{ fontWeight: 400, margin: 0 }}><input type="checkbox" checked={form.expertise.includes(x)} onChange={() => toggle(x)} /> {x}</label>)}</div>
            <div className="row" style={{ marginTop: 18, justifyContent: 'flex-end' }}>
              <button type="button" className="btn" onClick={() => setForm(null)}>Cancel</button>
              <button className="btn primary" disabled={busy}>{busy ? 'Saving...' : 'Save'}</button>
            </div>
          </form>
        </div>
      )}
      {reset && (
        <Confirm title="Reset password?" confirmLabel="Reset" onCancel={() => setReset(null)}
          onConfirm={async () => { try { const r = await api.resetPassword(reset.user_id); setSecret({ email: r.email, password: r.temporary_password }); setReset(null); } catch (e) { setError(e.message); setReset(null); } }}>
          {reset.name} is signed out everywhere and receives a new temporary password.
        </Confirm>
      )}
      {resetMfa && (
        <Confirm title="Reset two-step sign-in?" confirmLabel="Reset" onCancel={() => setResetMfa(null)}
          onConfirm={async () => {
            const u = resetMfa;
            setResetMfa(null); setError('');
            try { await api.resetMfa(u.user_id); setNotice(`Two-step sign-in was reset for ${u.email}. They set up their authenticator app again at the next sign-in.`); }
            catch (e) { setError(e.message); }
          }}>
          Use this when {resetMfa.name} lost or replaced their phone. Their authenticator app stops working, they are signed out everywhere, and the next sign-in asks them to add the app again.
        </Confirm>
      )}
    </>
  );
}
