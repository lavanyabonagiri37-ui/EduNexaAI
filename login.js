const authForm = document.getElementById('authForm');
const emailInput = document.getElementById('email');
const passwordInput = document.getElementById('password');
const togglePwdBtn = document.getElementById('togglePwdBtn');
const message = document.getElementById('authMessage');
const submitBtn = document.getElementById('submitBtn');
const signInTab = document.getElementById('signInTab');
const registerTab = document.getElementById('registerTab');
let mode = 'signin';

if (localStorage.getItem('campusCompassSession')) location.replace('index.html');

function setMode(next) {
  mode = next;
  signInTab.classList.toggle('active', mode === 'signin');
  registerTab.classList.toggle('active', mode === 'register');
  submitBtn.innerHTML = mode === 'signin' ? 'Sign in <span>↗</span>' : 'Create account <span>↗</span>';
  passwordInput.autocomplete = mode === 'signin' ? 'current-password' : 'new-password';
  message.textContent = '';
  message.className = 'message';
}

signInTab.addEventListener('click', () => setMode('signin'));
registerTab.addEventListener('click', () => setMode('register'));

if (togglePwdBtn && passwordInput) {
  togglePwdBtn.addEventListener('click', () => {
    const show = passwordInput.type === 'password';
    passwordInput.type = show ? 'text' : 'password';
    togglePwdBtn.textContent = show ? 'Hide' : 'Show';
    togglePwdBtn.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
  });
}

async function hashPassword(password) {
  const data = new TextEncoder().encode(password);
  const salt = crypto.getRandomValues(new Uint8Array(16));
  const key = await crypto.subtle.importKey('raw', data, 'PBKDF2', false, ['deriveBits']);
  const bits = await crypto.subtle.deriveBits({ name: 'PBKDF2', salt, iterations: 120000, hash: 'SHA-256' }, key, 256);
  return { salt: Array.from(salt), hash: Array.from(new Uint8Array(bits)) };
}

async function verifyPassword(password, stored) {
  const data = new TextEncoder().encode(password);
  const salt = new Uint8Array(stored.salt);
  const key = await crypto.subtle.importKey('raw', data, 'PBKDF2', false, ['deriveBits']);
  const bits = await crypto.subtle.deriveBits({ name: 'PBKDF2', salt, iterations: 120000, hash: 'SHA-256' }, key, 256);
  const actual = Array.from(new Uint8Array(bits));
  return actual.length === stored.hash.length && actual.every((v, i) => v === stored.hash[i]);
}

let resolvedStudentApi = '';
async function syncWithBackend(endpoint, payload) {
  const candidates = resolvedStudentApi
    ? [resolvedStudentApi]
    : (window.location && window.location.protocol === 'file:' ? ['http://127.0.0.1:8000'] : ((window.location.port === '8000' || window.location.port === '8128') ? [''] : ['', 'http://127.0.0.1:8000']));
  for (let i = 0; i < candidates.length; i++) {
    const base = candidates[i];
    try {
      const res = await fetch(`${base}${endpoint}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      if ((res.status === 404 || res.status === 405 || res.status === 501) && i < candidates.length - 1) continue;
      if (base) resolvedStudentApi = base;
      const data = await res.json().catch(() => ({}));
      return { reachable: true, ok: res.ok, status: res.status, data };
    } catch (_) { /* try next candidate */ }
  }
  return { reachable: false };
}

authForm.addEventListener('submit', async e => {
  e.preventDefault();
  message.textContent = '';
  message.className = 'message';
  const email = emailInput.value.trim().toLowerCase();
  const password = passwordInput.value;
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
    message.textContent = 'Please enter a valid email address.';
    return;
  }
  if (password.length < 6) {
    message.textContent = 'Use at least 6 characters for the password.';
    return;
  }
  submitBtn.disabled = true;
  try {
    const users = JSON.parse(localStorage.getItem('campusCompassUsers') || '{}');

    if (mode === 'register') {
      const api = await syncWithBackend('/api/auth/register', { email, password, full_name: email.split('@')[0] });
      if (api.reachable && !api.ok) {
        message.textContent = api.data.detail || 'Could not create account.';
        return;
      }
      if (!api.reachable && users[email]) {
        message.textContent = 'An account with this email already exists. Please sign in.';
        return;
      }
      users[email] = { password: await hashPassword(password) };
      localStorage.setItem('campusCompassUsers', JSON.stringify(users));
    } else {
      const api = await syncWithBackend('/api/auth/login', { email, password });
      if (api.reachable) {
        if (api.status === 403) {
          message.textContent = api.data.detail || 'This account has been deactivated.';
          return;
        }
        if (!api.ok) {
          // If user existed only in browser localStorage prior to SQLite migration, verify & register in DB
          if (users[email] && (await verifyPassword(password, users[email].password))) {
            await syncWithBackend('/api/auth/register', { email, password, full_name: email.split('@')[0] });
          } else {
            message.textContent = api.data.detail || 'Email or password is incorrect.';
            return;
          }
        }
      } else {
        if (!users[email] || !(await verifyPassword(password, users[email].password))) {
          message.textContent = 'Email or password is incorrect. If this is your first time, create an account.';
          return;
        }
      }
    }

    localStorage.setItem('campusCompassSession', JSON.stringify({ email, loginAt: new Date().toISOString() }));
    message.textContent = 'Success! Opening EduNexaAI…';
    message.className = 'message success';
    location.href = 'index.html';
  } catch (err) {
    message.textContent = 'Your browser could not complete sign-in. Please use a modern browser on localhost.';
    console.error(err);
  } finally {
    submitBtn.disabled = false;
  }
});
