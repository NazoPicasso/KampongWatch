// Background service worker (MV3).
// Scam scan runs here; Veritas progressive checks run in the popup for live UI updates.

import { scanURL, scanPage } from '../lib/api.js';
import { extractPageData } from '../content/extract-page.js';
import { formatScrapedText, safeFilename, triggerDownload } from '../lib/page-export.js';
import { getScanConsent, pageKey, setScanConsent, verdictKey } from '../lib/scan-consent.js';

console.log('[KampongWatch] service worker booted');

const BADGE = {
  safe: { text: '✓', color: '#4a8a3a' },
  warn: { text: '!', color: '#d68b1a' },
  scam: { text: '✕', color: '#c8473e' },
};

const isWebUrl = (u) => /^https?:\/\//i.test(u || '');

async function setBadge(tabId, tier) {
  const b = BADGE[tier];
  if (!b) return;
  await chrome.action.setBadgeText({ tabId, text: b.text });
  await chrome.action.setBadgeBackgroundColor({ tabId, color: b.color });
}

async function clearBadge(tabId) {
  await chrome.action.setBadgeText({ tabId, text: '' });
}

async function getPageData(tabId) {
  try {
    const [{ result } = {}] = await chrome.scripting.executeScript({
      target: { tabId },
      func: extractPageData,
    });
    return result || {};
  } catch {
    return {};
  }
}

function logPageExtract(data = {}) {
  const text = data.text || '';
  console.log('[KampongWatch] ── page extract ──');
  console.log('[KampongWatch] url:   ', data.url || '(unknown)');
  console.log('[KampongWatch] title: ', data.title || '(untitled)');
  console.log('[KampongWatch] text:  ', `${text.length} chars`);
}

async function exportPageData(tabId, url) {
  const data = await getPageData(tabId);
  if (!data.text && !data.html) {
    throw new Error('Could not read this page (restricted or empty).');
  }
  logPageExtract({ ...data, url: data.url || url });

  const base = safeFilename(data.title || 'page');
  const filename = `${base}_scraped.txt`;
  await triggerDownload(
    filename,
    new Blob([formatScrapedText({ ...data, url: data.url || url })], { type: 'text/plain' }),
  );
  return { ...data, downloadFilename: filename };
}

async function scanAndCache(tabId, url, data, { forceRefresh = false } = {}) {
  const vKey = verdictKey(url);
  const pKey = pageKey(url);

  if (!forceRefresh) {
    const consent = await getScanConsent(url);
    if (consent === 'declined') {
      throw new Error('Scan declined for this page');
    }
    if (!consent && data == null) {
      throw new Error('Scan not authorized — accept the page prompt first');
    }
  }

  if (forceRefresh) {
    await chrome.storage.session.remove([vKey, pKey, `veritas:${url}`]);
  }

  const cached = forceRefresh ? null : (await chrome.storage.session.get(vKey))[vKey];
  const page = data != null ? data : await getPageData(tabId);
  const pageSummary = {
    title: page.title || '',
    url: page.url || url,
    text: page.text || '',
    html: page.html || '',
    images: page.images || [],
  };

  if (cached) {
    if (tabId != null) setBadge(tabId, cached.tier);
    return { verdict: cached, page: pageSummary };
  }

  logPageExtract({ ...page, url });
  await setScanConsent(url, 'accepted');

  const verdict = await scanPage({
    url,
    html: page.html || '',
    text: page.text || '',
    images: page.images || [],
  });

  await chrome.storage.session.set({ [vKey]: verdict, [pKey]: pageSummary });
  if (tabId != null) setBadge(tabId, verdict.tier);
  return { verdict, page: pageSummary };
}

async function isFocusedActiveTab(tabId) {
  const [active] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  return active?.id === tabId;
}

async function syncBadgeForTab(tab) {
  const cached = (await chrome.storage.session.get(verdictKey(tab.url)))[verdictKey(tab.url)];
  if (cached) {
    setBadge(tab.id, cached.tier);
  } else {
    clearBadge(tab.id);
  }
}

// Badge-only listeners — the popup opens only when the user clicks the icon.
chrome.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
  if (changeInfo.status !== 'complete' || !isWebUrl(tab.url)) return;
  syncBadgeForTab(tab).catch(() => {});
});

chrome.tabs.onActivated.addListener(async ({ tabId }) => {
  try {
    const tab = await chrome.tabs.get(tabId);
    if (isWebUrl(tab.url)) syncBadgeForTab(tab).catch(() => {});
  } catch {
    /* tab gone */
  }
});

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({
    id: 'kw-check-link',
    title: 'Check link with KampongWatch',
    contexts: ['link'],
  });
});

chrome.contextMenus.onClicked.addListener(async (info) => {
  if (info.menuItemId !== 'kw-check-link' || !info.linkUrl) return;
  try {
    const verdict = await scanURL(info.linkUrl);
    await chrome.storage.session.set({ [verdictKey(info.linkUrl)]: verdict });
    notifyVerdict(verdict);
  } catch (e) {
    console.warn('[KampongWatch] context-menu scan failed:', e);
  }
});

function notifyVerdict(verdict) {
  const tierWord = { safe: 'Looks safe', warn: 'Suspicious', scam: 'Likely scam' }[verdict.tier];
  chrome.notifications.create({
    type: 'basic',
    iconUrl: 'icon-128.png',
    title: `KampongWatch — ${tierWord}`,
    message: `${verdict.subject}\n${verdict.reasons[0] || ''}`,
    priority: verdict.tier === 'scam' ? 2 : 0,
  });
}

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg?.type === 'SCAN_URL') {
    scanURL(msg.url)
      .then((verdict) => sendResponse({ ok: true, verdict }))
      .catch((err) => sendResponse({ ok: false, error: String(err) }));
    return true;
  }
  if (msg?.type === 'SCAN_PAGE') {
    scanAndCache(msg.tabId, msg.url, null, { forceRefresh: !!msg.forceRefresh })
      .then(({ verdict, page }) => sendResponse({ ok: true, verdict, page }))
      .catch((err) => sendResponse({ ok: false, error: String(err) }));
    return true;
  }
  if (msg?.type === 'SCAN_PAGE_DATA') {
    scanAndCache(_sender.tab?.id, msg.url, msg.data || {}, { forceRefresh: !!msg.forceRefresh })
      .then(({ verdict, page }) => sendResponse({ ok: true, verdict, page }))
      .catch((err) => sendResponse({ ok: false, error: String(err) }));
    return true;
  }
  if (msg?.type === 'EXPORT_PAGE') {
    exportPageData(msg.tabId, msg.url)
      .then((data) => sendResponse({ ok: true, data }))
      .catch((err) => sendResponse({ ok: false, error: String(err) }));
    return true;
  }
  return false;
});
