// Authentication with Amazon Cognito (SRP). Tokens are kept by the SDK in localStorage and refreshed automatically.
import { CognitoUserPool, CognitoUser, AuthenticationDetails } from 'amazon-cognito-identity-js';

let config = null;
let pool = null;
let pendingUser = null; // user waiting for a new password after first sign-in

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

export function signIn(email, password) {
  if (config?.demo) {
    const isAdmin = email.startsWith('admin');
    localStorage.setItem(DEMO_KEY, JSON.stringify({ idToken: 'demo', isAdmin }));
    return Promise.resolve({ status: 'OK' });
  }
  const user = new CognitoUser({ Username: email.trim(), Pool: pool });
  return new Promise((resolve, reject) => {
    user.authenticateUser(new AuthenticationDetails({ Username: email.trim(), Password: password }), {
      onSuccess: () => resolve({ status: 'OK' }),
      onFailure: (e) => reject(new Error(e.code === 'NotAuthorizedException' || e.code === 'UserNotFoundException' ? 'Incorrect email or password.' : e.message)),
      newPasswordRequired: () => {
        pendingUser = user;
        resolve({ status: 'NEW_PASSWORD' });
      },
    });
  });
}

export function setNewPassword(password) {
  if (config?.demo) return Promise.resolve();
  return new Promise((resolve, reject) => {
    if (!pendingUser) return reject(new Error('Your sign-in expired. Sign in again.'));
    pendingUser.completeNewPasswordChallenge(password, {}, {
      onSuccess: () => { pendingUser = null; resolve(); },
      onFailure: (e) => reject(new Error(e.message)),
    });
  });
}

export function signOut() {
  if (config?.demo) localStorage.removeItem(DEMO_KEY);
  else pool.getCurrentUser()?.signOut();
}
