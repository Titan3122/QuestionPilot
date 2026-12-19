import { useEffect, useState } from 'react';
import { signIn, setNewPassword, startMfaSetup, confirmMfaSetup, sendMfaCode } from '../auth.js';
import { Alert, Field } from '../components/ui.jsx';
import { validatePassword } from '../validate.js';

const isCode = (c) => /^\d{6}$/.test(c.trim());
const groups = (secret) => secret.match(/.{1,4}/g).join(' ');

// Screens 01 (sign in), 02 (set new password at first sign-in), and two-step sign-in:
// set up an authenticator app (once) and enter its 6-digit code (every sign-in).
export default function Login({ onSignedIn }) {
  const [step, setStep] = useState('signin');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [pw1, setPw1] = useState('');
  const [pw2, setPw2] = useState('');
  const [code, setCode] = useState('');
  const [setup, setSetup] = useState(null); // { secret, uri } of the authenticator app being added
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  // Decide the next screen from the result of a sign-in step.
  async function next(r) {
    setCode('');
    if (r.status === 'NEW_PASSWORD') setStep('newpw');
    else if (r.status === 'MFA_SETUP') setStep('mfasetup');
    else if (r.status === 'MFA_CODE') setStep('mfacode');
    else await onSignedIn();
  }

  useEffect(() => {
    if (step !== 'mfasetup' || setup) return;
    startMfaSetup().then(setSetup).catch((err) => setError(err.message));
  }, [step, setup]);

  async function run(action) {
    setBusy(true); setError('');
    try { await next(await action()); } catch (err) { setError(err.message); } finally { setBusy(false); }
  }

  function submitSignIn(e) {
    e.preventDefault();
    if (!email.trim() || !password) return setError('Enter your email and password.');
    run(() => signIn(email, password));
  }

  function submitNewPassword(e) {
    e.preventDefault();
    const msg = validatePassword(pw1, pw2);
    if (msg) return setError(msg);
    run(() => setNewPassword(pw1));
  }

  function submitSetup(e) {
    e.preventDefault();
    if (!isCode(code)) return setError('Enter the 6-digit code shown in the app.');
    run(() => confirmMfaSetup(code));
  }

  function submitCode(e) {
    e.preventDefault();
    if (!isCode(code)) return setError('Enter the 6-digit code shown in the app.');
    run(() => sendMfaCode(code));
  }

  const codeField = (
    <Field label="6-digit code">
      <input inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code}
        onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))} autoFocus />
    </Field>
  );

  return (
    <div className="login">
      <h1>QuestionPilot</h1>
      <p>Answer security questionnaires in minutes</p>
      <div className="card">
        {step === 'signin' && (
          <form onSubmit={submitSignIn} noValidate>
            <h3>Sign in</h3>
            <Alert>{error}</Alert>
            <Field label="Email"><input type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} autoFocus /></Field>
            <Field label="Password"><input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
            <button className="btn primary" style={{ width: '100%', marginTop: 18 }} disabled={busy}>{busy ? 'Signing in...' : 'Sign in'}</button>
            <p className="hint">Forgot your password or lost your phone? Ask your administrator to reset it.</p>
          </form>
        )}
        {step === 'newpw' && (
          <form onSubmit={submitNewPassword} noValidate>
            <h3>Choose a new password</h3>
            <Alert kind="info">This is your first sign-in. Set a password of your own to continue.</Alert>
            <Alert>{error}</Alert>
            <Field label="New password" hint="At least 12 characters with upper and lower case letters, a number and a symbol."><input type="password" autoComplete="new-password" value={pw1} onChange={(e) => setPw1(e.target.value)} autoFocus /></Field>
            <Field label="Confirm password"><input type="password" autoComplete="new-password" value={pw2} onChange={(e) => setPw2(e.target.value)} /></Field>
            <button className="btn primary" style={{ width: '100%', marginTop: 18 }} disabled={busy}>{busy ? 'Saving...' : 'Save and continue'}</button>
          </form>
        )}
        {step === 'mfasetup' && (
          <form onSubmit={submitSetup} noValidate>
            <h3>Set up two-step sign-in</h3>
            <Alert kind="info">QuestionPilot holds your company's security documents, so every sign-in also needs a code from an authenticator app on your phone.</Alert>
            <Alert>{error}</Alert>
            <ol className="hint" style={{ paddingLeft: 18 }}>
              <li>Install an authenticator app, for example Google Authenticator or Microsoft Authenticator.</li>
              <li>In the app, add an account and choose to enter a setup key. Use the account name QuestionPilot and this key (time based):</li>
            </ol>
            {setup ? (
              <>
                <p style={{ fontFamily: 'Consolas, monospace', fontSize: 15, letterSpacing: 1, wordBreak: 'break-all', userSelect: 'all', background: '#f1f3f5', padding: '8px 10px', borderRadius: 4 }}>{groups(setup.secret)}</p>
                <p className="hint">On this phone? <a href={setup.uri}>Open the key in the authenticator app</a>.</p>
              </>
            ) : <p className="hint">Creating your key...</p>}
            <p className="hint">3. Enter the 6-digit code the app now shows.</p>
            {codeField}
            <button className="btn primary" style={{ width: '100%', marginTop: 18 }} disabled={busy || !setup}>{busy ? 'Checking...' : 'Turn on and continue'}</button>
          </form>
        )}
        {step === 'mfacode' && (
          <form onSubmit={submitCode} noValidate>
            <h3>Enter your code</h3>
            <Alert kind="info">Open your authenticator app and enter the current code for QuestionPilot.</Alert>
            <Alert>{error}</Alert>
            {codeField}
            <button className="btn primary" style={{ width: '100%', marginTop: 18 }} disabled={busy}>{busy ? 'Checking...' : 'Sign in'}</button>
          </form>
        )}
      </div>
    </div>
  );
}
