// profile-log.js — read/write My Logs via the profiles.log JSON column

import { appendProfileLog } from './api.js';
import { getSession } from './login.jsx';

export function canLog() {
  const session = getSession();
  return !!(session?.user_id && !session?.isGuest);
}

function activeUserId() {
  const session = getSession();
  if (!session?.user_id || session.isGuest) return null;
  return session.user_id;
}

export function formatLogWhen(iso) {
  if (!iso) return '';
  const then = new Date(iso);
  if (Number.isNaN(then.getTime())) return '';
  const sec = Math.floor((Date.now() - then.getTime()) / 1000);
  if (sec < 45) return 'just now';
  if (sec < 3600) return `${Math.floor(sec / 60)}m ago`;
  if (sec < 86400) return `${Math.floor(sec / 3600)}h ago`;
  if (sec < 604800) return `${Math.floor(sec / 86400)}d ago`;
  return then.toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
}

export async function logCheck({ url, input_type, verdict, reasons = [], summary = '' }) {
  const userId = activeUserId();
  if (!userId) return null;
  return appendProfileLog(userId, [{
    type: 'check',
    url,
    input_type,
    verdict,
    reasons,
    summary: summary || undefined,
  }]);
}

export async function logVote({ target, vote, webpage_id }) {
  const userId = activeUserId();
  if (!userId) return null;
  return appendProfileLog(userId, [{
    type: 'vote',
    target,
    vote,
    webpage_id: webpage_id || undefined,
  }]);
}

export async function logTrivia({ scam_type = '' } = {}) {
  const userId = activeUserId();
  if (!userId) return null;
  // Server awards +1 karma (credibility) per trivia entry; returns updated profile.
  return appendProfileLog(userId, [{
    type: 'trivia',
    summary: scam_type ? `Trivia: ${scam_type}` : 'Trivia',
  }]);
}

export async function logVisit({ url, flag }) {
  const userId = activeUserId();
  if (!userId) return null;
  return appendProfileLog(userId, [{
    type: 'visit',
    url,
    flag,
  }]);
}
