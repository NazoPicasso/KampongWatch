// Content script — web.whatsapp.com.
// Goal 6: watch incoming message bubbles, pull any links out of them, ask the
// background worker to scan, and pin a coloured verdict pill onto the bubble.
// Best-effort: WhatsApp's DOM/class names change often, so selectors are kept
// broad and every bubble is processed at most once.

console.log('[KampongWatch] content script active on', location.host);

const PROCESSED = 'data-kw-checked';
const URL_RE = /\b((?:https?:\/\/)?[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:\/[^\s]*)?)/gi;

const PILL = {
  safe: { label: 'SAFE', bg: '#4a8a3a' },
  warn: { label: 'SUSPICIOUS', bg: '#d68b1a' },
  scam: { label: 'SCAM', bg: '#c8473e' },
};

// Inject pill styles once.
const style = document.createElement('style');
style.textContent = `
  .kw-pill {
    display: inline-flex; align-items: center; gap: 4px;
    margin-top: 4px; padding: 2px 7px;
    font: 700 11px/1.4 system-ui, sans-serif;
    letter-spacing: 0.04em; color: #fff; border-radius: 4px;
    opacity: 0; transform: translateY(3px);
    transition: opacity 200ms cubic-bezier(0.23,1,0.32,1),
                transform 200ms cubic-bezier(0.23,1,0.32,1);
  }
  .kw-pill[data-in] { opacity: 1; transform: translateY(0); }
  .kw-pill::before { content: '🛡'; font-size: 11px; }
  @media (prefers-reduced-motion: reduce) {
    .kw-pill { transition: opacity 160ms ease; transform: none; }
  }
`;
document.documentElement.appendChild(style);

function extractUrls(text) {
  const out = [];
  let m;
  URL_RE.lastIndex = 0;
  while ((m = URL_RE.exec(text)) !== null) {
    const cand = m[1];
    if (cand.includes('.') && cand.length > 4) out.push(cand);
  }
  return out;
}

function attachPill(bubble, verdict) {
  const cfg = PILL[verdict.tier];
  if (!cfg) return;
  const pill = document.createElement('div');
  pill.className = 'kw-pill';
  pill.style.background = cfg.bg;
  pill.textContent = cfg.label;
  pill.title = verdict.reasons?.[0] || '';
  bubble.appendChild(pill);
  // next frame → trigger the enter transition (Emil: enter from offset+fade)
  requestAnimationFrame(() => pill.setAttribute('data-in', ''));
}

function scan(url) {
  return new Promise((resolve) => {
    try {
      chrome.runtime.sendMessage({ type: 'SCAN_URL', url }, (res) => {
        if (chrome.runtime.lastError || !res?.ok) return resolve(null);
        resolve(res.verdict);
      });
    } catch {
      resolve(null);
    }
  });
}

async function processBubble(bubble) {
  if (bubble.hasAttribute(PROCESSED)) return;
  bubble.setAttribute(PROCESSED, '');

  const text = bubble.innerText || '';
  const urls = extractUrls(text);
  if (urls.length === 0) return;

  const verdict = await scan(urls[0]);
  // Only flag the ones worth a user's attention.
  if (verdict && verdict.tier !== 'safe') attachPill(bubble, verdict);
}

function sweep(root = document) {
  root.querySelectorAll('div.message-in, div.message-out').forEach(processBubble);
}

// Observe the chat for newly rendered messages.
const observer = new MutationObserver((mutations) => {
  for (const mut of mutations) {
    for (const node of mut.addedNodes) {
      if (node.nodeType !== 1) continue;
      if (node.matches?.('div.message-in, div.message-out')) processBubble(node);
      else sweep(node);
    }
  }
});
observer.observe(document.body, { childList: true, subtree: true });

// Initial pass for messages already on screen.
sweep();
