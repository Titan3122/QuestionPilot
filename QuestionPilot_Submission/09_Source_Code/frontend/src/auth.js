// Authentication with Amazon Cognito (SRP). Tokens are kept by the SDK in localStorage and refreshed automatically.
import { CognitoUserPool, CognitoUser, AuthenticationDetails } from 'amazon-cognito-identity-js';

let config = null;
let pool = null;
let pendingUser = null; // user in the middle of sign-in: new password, authenticator set-up or 6-digit code

export async function loadConfig() {
  const res = await fetch('/config.json', { cache: 'no-store' });
  config = await res.json();
  if (!config.demo) pool = new CognitoUserPool({ UserPoolId: config.userPoolId, ClientId: config.clientId });
  return config;
}

const DEMO_KEY = 'qp_demo_session'; // only used when config.demo is true (screenshots and UI tests)

export function groupsOf(idToken) {
  try {
    const payload = JSON.parse(atob(idToken.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')));
    return payload['cognito:groups'] || [];
  } catch {
    return [];
  }
}

function sessionOf(session) {
  const idToken = session.getIdToken().getJwtToken();
  return { idToken, isAdmin: groupsOf(idToken).includes('admin') };
}

export function currentSession() {
  if (config?.demo) {
    const raw = localStorage.getItem(DEMO_KEY);
    return Promise.resolve(raw ? JSON.parse(raw) : null);
  }
  return new Promise((resolve) => {
    const user = pool.getCurrentUser();
    if (!user) return resolve(null);
    user.getSession((err, session) => (err || !session?.isValid() ? resolve(null) : resolve(sessionOf(session))));
  });
}

// Two-step sign-in (authenticator app, TOTP). The pool allows it ("OPTIONAL") and the app requires it: a user who
// signs in without it is sent to the set-up step, and the API refuses their requests (MFA_REQUIRED).
const MFA_ISSUER = 'QuestionPilot';

function hasTotp(user) {
  return new Promise((resolve, reject) => {
    user.getUserData((err, data) => (err ? reject(err) : resolve((data?.UserMFASettingList || []).includes('SOFTWARE_TOKEN_MFA'))),
      { bypassCache: true });
  });
}

// Callbacks shared by the password step and the new-password step. Resolves with the next step for the sign-in screen.
function authCallbacks(user, resolve, reject, wrongPasswordMessage) {
  return {
    onSuccess: async () => {
      try {
        if (await hasTotp(user)) { pendingUser = null; resolve({ status: 'OK' }); }
        else { pendingUser = user; resolve({ status: 'MFA_SETUP' }); }
      } catch (e) { reject(new Error(e.message)); }
    },
    onFailure: (e) => reject(new Error(wrongPasswordMessage && (e.code === 'NotAuthorizedException' || e.code === 'UserNotFoundException') ? wrongPasswordMessage : e.message)),
    newPasswordRequired: () => { pendingUser = user; resolve({ status: 'NEW_PASSWORD' }); },
    totpRequired: () => { pendingUser = user; resolve({ status: 'MFA_CODE' }); },
    mfaSetup: () => { pendingUser = user; resolve({ status: 'MFA_SETUP' }); },
  };
}

export function signIn(email, password) {
  if (config?.demo) {
    const isAdmin = email.startsWith('admin');
    localStorage.setItem(DEMO_KEY, JSON.stringify({ idToken: 'demo', isAdmin }));
    return Promise.resolve({ status: 'OK' });
  }
  const user = new CognitoUser({ Username: email.trim(), Pool: pool });
  return new Promise((resolve, reject) => {
    user.authenticateUser(new AuthenticationDetails({ Username: email.trim(), Password: password }),
      authCallbacks(user, resolve, reject, 'Incorrect email or password.'));
  });
}

export function setNewPassword(password) {
  if (config?.demo) return Promise.resolve({ status: 'OK' });
  return new Promise((resolve, reject) => {
    if (!pendingUser) return reject(new Error('Your sign-in expired. Sign in again.'));
    pendingUser.completeNewPasswordChallenge(password, {}, authCallbacks(pendingUser, resolve, reject));
  });
}

// Step 1 of the set-up: Cognito creates a secret key for the authenticator app.
export function startMfaSetup() {
  return new Promise((resolve, reject) => {
    if (!pendingUser) return reject(new Error('Your sign-in expired. Sign in again.'));
    const user = pendingUser;
    user.associateSoftwareToken({
      associateSecretCode: (secret) => {
        const label = encodeURIComponent(`${MFA_ISSUER}:${user.getUsername()}`);
        resolve({ secret, uri: `otpauth://totp/${label}?secret=${secret}&issuer=${MFA_ISSUER}` });
      },
      onFailure: (e) => reject(new Error(e.message)),
    });
  });
}

// Step 2 of the set-up: the first code from the app proves it was added correctly; then the app is turned on.
export function confirmMfaSetup(code) {
  return new Promise((resolve, reject) => {
    if (!pendingUser) return reject(new Error('Your sign-in expired. Sign in again.'));
    const user = pendingUser;
    user.verifySoftwareToken(code.trim(), 'Authenticator app', {
      onSuccess: () => {
        user.setUserMfaPreference(null, { PreferredMfa: true, Enabled: true }, (err) => {
          if (err) return reject(new Error(err.message));
          pendingUser = null;
          resolve({ status: 'OK' });
        });
      },
      onFailure: (e) => reject(new Error(e.code === 'EnableSoftwareTokenMFAException' || e.code === 'CodeMismatchException'
        ? 'The code is not correct. Enter the current 6-digit code from the app.' : e.message)),
    });
  });
}

// Every later sign-in: the 6-digit code from the app.
export function sendMfaCode(code) {
  return new Promise((resolve, reject) => {
    if (!pendingUser) return reject(new Error('Your sign-in expired. Sign in again.'));
    pendingUser.sendMFACode(code.trim(), {
      onSuccess: () => { pendingUser = null; resolve({ status: 'OK' }); },
      onFailure: (e) => reject(new Error(e.code === 'CodeMismatchException' ? 'The code is not correct. Enter the current 6-digit code from the app.' : e.message)),
    }, 'SOFTWARE_TOKEN_MFA');
  });
}

export function signOut() {
  if (config?.demo) localStorage.removeItem(DEMO_KEY);
  else pool.getCurrentUser()?.signOut();
}
