import { useState } from 'react';
import { signIn, setNewPassword } from '../auth.js';
import { Alert, Field } from '../components/ui.jsx';
import { validatePassword } from '../validate.js';

// Screens 01 (sign in) and 02 (set new password at first sign-in).
export default function Login({ onSignedIn }) {
  const [step, setStep] = useState('signin');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [pw1, setPw1] = useState('');
  const [pw2, setPw2] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function submitSignIn(e) {
    e.preventDefault();
    if (!email.trim() || !password) return setError('Enter your email and password.');
    setBusy(true); setError('');
    try {
      const r = await signIn(email, password);
      if (r.status === 'NEW_PASSWORD') setStep('newpw'); else await onSignedIn();
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  }

  async function submitNewPassword(e) {
    e.preventDefault();
    const msg = validatePassword(pw1, pw2);
    if (msg) return setError(msg);
    setBusy(true); setError('');
    try { await setNewPassword(pw1); await onSignedIn(); } catch (err) { setError(err.message); } finally { setBusy(false); }
  }

  return (
    <div className="login">
      <h1>QuestionPilot</h1>
      <p>Answer security questionnaires in minutes</p>
      <div className="card">
        {step === 'signin' ? (
          <form onSubmit={submitSignIn} noValidate>
            <h3>Sign in</h3>
            <Alert>{error}</Alert>
            <Field label="Email"><input type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} autoFocus /></Field>
            <Field label="Password"><input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
            <button className="btn primary" style={{ width: '100%', marginTop: 18 }} disabled={busy}>{busy ? 'Signing in...' : 'Sign in'}</button>
            <p className="hint">Forgot your password? Ask your administrator to reset it.</p>
          </form>
        ) : (
          <form onSubmit={submitNewPassword} noValidate>
            <h3>Choose a new password</h3>
            <Alert kind="info">This is your first sign-in. Set a password of your own to continue.</Alert>
            <Alert>{error}</Alert>
            <Field label="New password" hint="At least 12 characters with upper and lower case letters, a number and a symbol."><input type="password" autoComplete="new-password" value={pw1} onChange={(e) => setPw1(e.target.value)} autoFocus /></Field>
            <Field label="Confirm password"><input type="password" autoComplete="new-password" value={pw2} onChange={(e) => setPw2(e.target.value)} /></Field>
            <button className="btn primary" style={{ width: '100%', marginTop: 18 }} disabled={busy}>{busy ? 'Saving...' : 'Save and continue'}</button>
          </form>
        )}
      </div>
    </div>
  );
}
