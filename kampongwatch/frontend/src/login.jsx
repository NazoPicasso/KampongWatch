// login.jsx
import React from 'react';
import { signIn, signUp } from './api.js';
// KampongWatch — the village gate (login).
// Sign in / sign up via the FastAPI backend → Supabase Auth.

const SESSION_STORAGE_KEY = 'kw_session_v1';
const LEGACY_STORAGE_KEY = 'kw_user_v1';

function readSession() {
  try {
    const raw = localStorage.getItem(SESSION_STORAGE_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch (e) {
    return null;
  }
}

function hasLogin() {
  try {
    if (readSession()) return true;
    return !!localStorage.getItem(LEGACY_STORAGE_KEY);
  } catch (e) {
    return false;
  }
}

function getLoginName() {
  const session = readSession();
  if (session?.user_name) return session.user_name;
  if (session?.email) return session.email.split('@')[0];
  try { return localStorage.getItem(LEGACY_STORAGE_KEY); } catch (e) { return null; }
}

function getSession() {
  return readSession();
}

function saveSession(session) {
  try {
    localStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(session));
    localStorage.setItem(LEGACY_STORAGE_KEY, session.user_name || session.email || 'guest');
  } catch (e) {}
}

function saveGuestSession() {
  saveSession({ isGuest: true, user_name: 'guest' });
}

function clearLogin() {
  try {
    localStorage.removeItem(SESSION_STORAGE_KEY);
    localStorage.removeItem(LEGACY_STORAGE_KEY);
  } catch (e) {}
}

function sessionFromAuthResponse(data) {
  return {
    isGuest: false,
    user_id: data.user.user_id,
    email: data.user.email,
    user_name: data.profile.user_name,
    credibility: data.profile.credibility,
    access_token: data.access_token,
    refresh_token: data.refresh_token,
    expires_in: data.expires_in,
  };
}

function LoginGate({ onEnter }) {
  const { useState, useRef } = React;
  const [mode, setMode] = useState('signin');
  const [email, setEmail] = useState('');
  const [userName, setUserName] = useState('');
  const [pwd, setPwd] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [exiting, setExiting] = useState(false);
  const handledRef = useRef(false);

  const finishEnter = (session) => {
    if (handledRef.current) return;
    handledRef.current = true;
    saveSession(session);
    setExiting(true);
    setTimeout(() => onEnter(session), 200);
  };

  const enterAsGuest = () => {
    if (handledRef.current) return;
    handledRef.current = true;
    saveGuestSession();
    setExiting(true);
    setTimeout(() => onEnter({ isGuest: true, user_name: 'guest' }), 200);
  };

  const submit = async () => {
    if (loading || handledRef.current) return;
    setError('');

    const trimmedEmail = email.trim();
    if (!trimmedEmail || !pwd) {
      setError('Email and password are required.');
      return;
    }
    if (pwd.length < 6) {
      setError('Password must be at least 6 characters.');
      return;
    }
    if (mode === 'signup' && !userName.trim()) {
      setError('Choose a username for the kampong.');
      return;
    }

    setLoading(true);
    try {
      const data = mode === 'signup'
        ? await signUp({
            email: trimmedEmail,
            password: pwd,
            user_name: userName.trim(),
          })
        : await signIn({ email: trimmedEmail, password: pwd });
      finishEnter(sessionFromAuthResponse(data));
    } catch (err) {
      setError(err.message || 'Could not reach the village gate.');
      setLoading(false);
    }
  };

  const onKey = (e) => { if (e.key === 'Enter') submit(); };

  const switchMode = (next) => {
    setMode(next);
    setError('');
  };

  return (
    <div className={`login-root theme-day ${exiting ? 'exiting' : ''}`}>
      <svg
        className="login-bg pixelart"
        viewBox="0 0 1600 900"
        preserveAspectRatio="xMidYMid slice"
        aria-hidden="true"
      >
        <defs>
          <linearGradient id="login-sky" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%"  stopColor="#6FC6E8" />
            <stop offset="60%" stopColor="#B5E5F4" />
            <stop offset="100%" stopColor="#D9F0F8" />
          </linearGradient>
        </defs>
        <rect width="1600" height="900" fill="url(#login-sky)" />
        <g transform="translate(1340 130)">
          <rect x="-44" y="-44" width="88" height="88" fill="#FFE082" opacity="0.25" />
          <rect x="-36" y="-36" width="72" height="72" fill="#FFE082" opacity="0.55" />
          <rect x="-28" y="-28" width="56" height="56" fill="#FFEB99" />
        </g>
        <polygon points="0,560 180,420 320,490 480,400 660,470 820,410 980,490 1160,420 1340,480 1500,430 1600,490 1600,620 0,620"
          fill="#6B8E5A" />
        <polygon points="0,620 220,520 420,570 620,500 820,560 1020,510 1240,580 1440,530 1600,580 1600,720 0,720"
          fill="#4F7A45" />
        <rect x="0" y="700" width="1600" height="200" fill="#7CB342" />
        <rect x="0" y="780" width="1600" height="120" fill="#689F38" />
        <g className="login-cloud" style={{ animation: 'login-drift 120s linear infinite' }}>
          <g transform="translate(-100 140)">
            <rect x="0"  y="0"  width="120" height="22" fill="#fff" />
            <rect x="22" y="-14" width="80" height="20" fill="#fff" />
            <rect x="0"  y="22" width="100" height="8" fill="#DAEAF1" />
          </g>
        </g>
        <g className="login-cloud" style={{ animation: 'login-drift 160s linear infinite', animationDelay: '-40s' }}>
          <g transform="translate(-100 240)">
            <rect x="0" y="0" width="90" height="18" fill="#fff" />
            <rect x="18" y="-12" width="55" height="16" fill="#fff" />
          </g>
        </g>
      </svg>

      <div className="login-vignette" aria-hidden="true" />

      <div className="login-card" role="dialog" aria-label="Village gate sign-in">
        <div className="login-chain login-chain-l" aria-hidden="true" />
        <div className="login-chain login-chain-r" aria-hidden="true" />

        <svg className="login-emblem pixelart" viewBox="0 0 64 64" aria-hidden="true">
          <polygon points="10,24 32,8 54,24" fill="#3A1A0A" />
          <polygon points="14,24 32,12 50,24" fill="#5D2B14" />
          <rect x="18" y="24" width="28" height="20" fill="#C68B5C" />
          <rect x="18" y="24" width="28" height="3"  fill="#A0664F" />
          <rect x="18" y="41" width="28" height="3"  fill="#6B3F2A" />
          <rect x="26" y="28" width="12" height="10" fill="#1A0F0A" />
          <rect x="28" y="30" width="8"  height="6"  fill="#FFD56B" />
          <rect x="20" y="44" width="4"  height="14" fill="#6B3F2A" />
          <rect x="40" y="44" width="4"  height="14" fill="#6B3F2A" />
          <rect x="26" y="50" width="12" height="2"  fill="#3D2817" />
          <rect x="31" y="2" width="2" height="8" fill="#3D2817" />
          <polygon points="33,2 42,5 33,8" fill="#c8473e" />
        </svg>

        <div className="login-title">KAMPONGWATCH</div>
        <div className="login-sub">· THE VILLAGE GATE ·</div>
        <div className="login-tagline">
          State your name, neighbour — and step inside.
        </div>

        <div className="login-tabs" role="tablist">
          <button
            role="tab"
            aria-selected={mode === 'signin'}
            className={`login-tab ${mode === 'signin' ? 'active' : ''}`}
            onClick={() => switchMode('signin')}
            disabled={loading}
          >SIGN IN</button>
          <button
            role="tab"
            aria-selected={mode === 'signup'}
            className={`login-tab ${mode === 'signup' ? 'active' : ''}`}
            onClick={() => switchMode('signup')}
            disabled={loading}
          >SIGN UP</button>
        </div>

        <div className="login-fields">
          <div className="login-field" style={{ '--i': 0 }}>
            <label htmlFor="lg-email">EMAIL</label>
            <input
              id="lg-email"
              type="email"
              autoComplete="email"
              placeholder="you@example.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              onKeyDown={onKey}
              autoFocus
              disabled={loading}
            />
          </div>
          {mode === 'signup' && (
            <div className="login-field" style={{ '--i': 1 }}>
              <label htmlFor="lg-name">USERNAME</label>
              <input
                id="lg-name"
                type="text"
                autoComplete="username"
                placeholder="e.g. pak_ali"
                value={userName}
                onChange={(e) => setUserName(e.target.value)}
                onKeyDown={onKey}
                disabled={loading}
              />
            </div>
          )}
          <div className="login-field" style={{ '--i': mode === 'signup' ? 2 : 1 }}>
            <label htmlFor="lg-pwd">PASSWORD</label>
            <input
              id="lg-pwd"
              type="password"
              autoComplete={mode === 'signin' ? 'current-password' : 'new-password'}
              placeholder="••••••••"
              value={pwd}
              onChange={(e) => setPwd(e.target.value)}
              onKeyDown={onKey}
              disabled={loading}
            />
          </div>
          {mode === 'signin' && (
            <div className="login-aux" style={{ '--i': 2 }}>
              <label className="login-check">
                <input type="checkbox" defaultChecked /> Remember me
              </label>
              <a className="login-link" onClick={(e) => e.preventDefault()} href="#">
                Forgot?
              </a>
            </div>
          )}
        </div>

        {error && (
          <div className="login-error" role="alert">{error}</div>
        )}

        <button
          className="login-btn login-btn-primary"
          style={{ '--i': 3 }}
          onClick={submit}
          disabled={loading}
        >
          {loading
            ? 'CHECKING THE GATE…'
            : (mode === 'signin' ? 'ENTER THE VILLAGE  →' : 'JOIN THE KAMPONG  →')}
        </button>

        <div className="login-divider" style={{ '--i': 4 }}>
          <span>or</span>
        </div>

        <button
          className="login-btn login-btn-ghost"
          style={{ '--i': 5 }}
          onClick={enterAsGuest}
          disabled={loading}
        >
          Enter as guest
        </button>

        <div className="login-footer" style={{ '--i': 6 }}>
          Accounts are stored securely via Supabase
        </div>
      </div>
    </div>
  );
}

export { LoginGate, hasLogin, getLoginName, getSession, clearLogin };
