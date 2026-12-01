import React, { useEffect, useRef, useState } from 'react';
import { scanPage, factCheckPageProgressive, scanPagePhantom } from '../lib/api.js';
import { getScanConsent, setScanConsent, verdictKey, pageKey } from '../lib/scan-consent.js';
import VeritasPanel from './VeritasPanel.jsx';
import PhantomPanel from './PhantomPanel.jsx';
import ScamPanel from './ScamPanel.jsx';
import { openDashboard } from './DashboardLink.jsx';

function hostOf(url = '') {
  try {
    return new URL(url).hostname.replace(/^www\./, '');
  } catch {
    return url;
  }
}

function TowerMark() {
  return (
    <svg className="kw-tower" viewBox="0 0 40 52" aria-hidden="true">
      <rect x="18" y="2" width="2" height="6" fill="#fff" />
      <rect x="20" y="3" width="7" height="4" fill="#c8473e" />
      <polygon points="8,16 20,6 32,16" fill="#3a1a0a" />
      <rect x="11" y="16" width="18" height="9" fill="#5d2b14" />
      <rect x="13" y="25" width="14" height="16" fill="#a0664f" />
      <rect x="17" y="29" width="6" height="6" fill="#1a0f0a" />
      <rect x="14" y="41" width="3" height="11" fill="#6b3f2a" />
      <rect x="23" y="41" width="3" height="11" fill="#6b3f2a" />
    </svg>
  );
}

const isExtension = typeof chrome !== 'undefined' && !!chrome.tabs;

const INITIAL_VERITAS = {
  status: 'EXTRACTING',
  claims_extracted: [],
  results: [],
  progress: { phase: 'extract', done: 0, total: 0 },
};

export default function App() {
  const [screen, setScreen] = useState('prompt');
  const [url, setUrl] = useState('');
  const [tabId, setTabId] = useState(null);
  const [verdict, setVerdict] = useState(null);
  const [veritas, setVeritas] = useState(null);
  const [phantom, setPhantom] = useState(null);
  const scanGen = useRef(0);

  useEffect(() => {
    if (!isExtension) {
      setUrl('https://verify-account-dbs.tk/login');
      setScreen('prompt');
      return;
    }
    chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
      const tab = tabs[0];
      const tabUrl = tab?.url || '';
      setUrl(tabUrl);
      setTabId(tab?.id ?? null);
      if (!tab?.id || !/^https?:\/\//i.test(tabUrl)) {
        setScreen('idle');
        return;
      }
      resolveInitialScreen(tab.id, tabUrl);
    });
  }, []);

  async function resolveInitialScreen(tid, tabUrl) {
    const consent = await getScanConsent(tabUrl);
    if (consent === 'declined') {
      setScreen('declined');
      return;
    }
    if (consent === 'accepted') {
      const store = await chrome.storage.session.get([verdictKey(tabUrl), pageKey(tabUrl)]);
      const cached = store[verdictKey(tabUrl)];
      if (cached) {
        showCachedResult(cached, store[pageKey(tabUrl)] || {}, tabUrl);
        return;
      }
      runFullScan({ tabId: tid, url: tabUrl }, false);
      return;
    }
    setScreen('prompt');
  }

  function showCachedResult(scamVerdict, page, tabUrl) {
    const gen = ++scanGen.current;
    setVerdict(scamVerdict);
    setScreen('verdict');
    runPhantomScan(page, gen);
    runVeritasProgressive(page, tabUrl, gen, scamVerdict?.tier);
  }

  async function runPhantomScan(page, gen) {
    setPhantom({ status: 'SCANNING', images_found: 0, faces_checked: 0, results: [] });
    await scanPagePhantom({
      images: page.images || [],
      onUpdate: (partial) => {
        if (gen !== scanGen.current) return;
        setPhantom((prev) => ({ ...prev, ...partial }));
      },
    });
  }

  async function runVeritasProgressive(page, tabUrl, gen, scamTier = 'safe') {
    setVeritas({ ...INITIAL_VERITAS, page_url: tabUrl });
    await factCheckPageProgressive({
      text: page.text || '',
      title: page.title || '',
      url: page.url || tabUrl,
      scamTier,
      onUpdate: (partial) => {
        if (gen !== scanGen.current) return;
        setVeritas((prev) => ({ ...prev, ...partial, scam_tier: scamTier }));
      },
    });
  }

  async function runFullScan({ tabId: tid, url: tabUrl, text, title }, forceRefresh) {
    const gen = ++scanGen.current;
    setScreen('scanning');
    setVeritas(null);
    setPhantom(null);
    setVerdict(null);

    try {
      let page = { text: text || '', title: title || '', url: tabUrl };
      let scamVerdict;

      if (isExtension && tid) {
        const resp = await new Promise((resolve, reject) => {
          chrome.runtime.sendMessage(
            { type: 'SCAN_PAGE', tabId: tid, url: tabUrl, forceRefresh },
            (r) => {
              if (chrome.runtime.lastError) return reject(chrome.runtime.lastError.message);
              if (!r?.ok) return reject(r?.error || 'scan failed');
              resolve(r);
            },
          );
        });
        page = resp.page || page;
        scamVerdict = resp.verdict;
      } else {
        scamVerdict = await scanPage({ url: tabUrl, html: '', text: page.text });
      }

      if (gen !== scanGen.current) return;
      setVerdict(scamVerdict);
      setScreen('verdict');
      runPhantomScan(page, gen);
      await runVeritasProgressive(page, tabUrl, gen, scamVerdict?.tier);
    } catch (e) {
      if (gen !== scanGen.current) return;
      setVerdict({
        tier: 'warn',
        title: 'COULD NOT CHECK',
        confidence: 0,
        subject: tabUrl,
        reasons: [String(e)],
      });
      setScreen('verdict');
    }
  }

  async function handleAcceptScan() {
    if (!url) return;
    await setScanConsent(url, 'accepted');
    if (isExtension && tabId) {
      runFullScan({ tabId, url }, false);
      return;
    }
    runFullScan({ url, text: '', title: 'Demo page' }, false);
  }

  async function handleDeclineScan() {
    if (!url) return;
    await setScanConsent(url, 'declined');
    setVerdict(null);
    setVeritas(null);
    setPhantom(null);
    setScreen('declined');
  }

  async function handleRescan() {
    if (!isExtension || !url) return;
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab?.id) return;
    const tabUrl = tab.url || url;
    await setScanConsent(tabUrl, 'accepted');
    runFullScan({ tabId: tab.id, url: tabUrl }, true);
  }

  async function handleExportPage() {
    if (!isExtension) return;
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab?.id || !/^https?:\/\//i.test(tab.url || '')) {
      alert('Open a normal http(s) page first.');
      return;
    }
    chrome.runtime.sendMessage(
      { type: 'EXPORT_PAGE', tabId: tab.id, url: tab.url },
      (res) => {
        if (chrome.runtime.lastError || !res?.ok) {
          alert(res?.error || chrome.runtime.lastError?.message || 'Export failed');
          return;
        }
        alert(`Saved as ${res.data?.downloadFilename || 'scraped.txt'}`);
      },
    );
  }

  const veritasBusy = veritas && ['EXTRACTING', 'CHECKING'].includes(veritas.status);
  const phantomBusy = phantom && phantom.status === 'SCANNING';

  return (
    <div className="kw-pop">
      <header className="kw-head">
        <div className="kw-head-text">
          <div className="kw-title">KampongWatch</div>
          <div className="kw-sub">Watch · Warn · Protect</div>
          {url && screen === 'verdict' && (
            <div className="kw-head-url">{hostOf(url)}</div>
          )}
        </div>
        <TowerMark />
      </header>

      <main className="kw-body">
        {screen === 'idle' && (
          <div className="kw-screen kw-panel-stack" key="idle">
            <p className="kw-section-empty">This page cannot be scanned automatically.</p>
            <button type="button" className="kw-btn kw-btn-wood" onClick={openDashboard}>
              Open Village Dashboard
            </button>
          </div>
        )}

        {screen === 'prompt' && (
          <div className="kw-screen kw-panel-stack kw-prompt" key="prompt">
            <section className="kw-section kw-prompt-card">
              <p className="kw-prompt-ask">Scan this page for scams?</p>
              <p className="kw-prompt-note">
                KampongWatch will read this page only if you choose to scan.
                Nothing is sent until you say yes.
              </p>
              {url && <p className="kw-prompt-host">{hostOf(url)}</p>}
              <div className="kw-prompt-actions">
                <button type="button" className="kw-btn kw-btn-wood" onClick={handleAcceptScan}>
                  Yes, scan this page
                </button>
                <button type="button" className="kw-btn kw-btn-secondary" onClick={handleDeclineScan}>
                  Not now
                </button>
                <button type="button" className="kw-btn kw-btn-secondary kw-prompt-shot" onClick={openDashboard}>
                  Open Village Dashboard
                </button>
              </div>
            </section>
          </div>
        )}

        {screen === 'declined' && (
          <div className="kw-screen kw-panel-stack kw-prompt" key="declined">
            <section className="kw-section kw-prompt-card">
              <p className="kw-prompt-ask">Scan skipped</p>
              <p className="kw-prompt-note">
                This page was not scanned. You can change your mind anytime.
              </p>
              {url && <p className="kw-prompt-host">{hostOf(url)}</p>}
              <div className="kw-prompt-actions">
                <button type="button" className="kw-btn kw-btn-wood" onClick={handleAcceptScan}>
                  Scan this page
                </button>
                <button type="button" className="kw-btn kw-btn-secondary kw-prompt-shot" onClick={openDashboard}>
                  Open Village Dashboard
                </button>
              </div>
            </section>
          </div>
        )}

        {screen === 'scanning' && (
          <div className="kw-screen kw-scanning" key="scanning">
            <div className="kw-spinner" />
            <div className="kw-scanning-text">Reading page…</div>
            <div className="kw-scanning-sub">Scam check — Veritas loads next</div>
            {url && <div className="kw-scanning-host">{hostOf(url)}</div>}
          </div>
        )}

        {screen === 'verdict' && (
          <div className="kw-screen kw-panel-stack" key="verdict">
            <ScamPanel verdict={verdict} />
            <PhantomPanel phantom={phantom} busy={phantomBusy} />
            <VeritasPanel veritas={veritas} busy={veritasBusy} />
          </div>
        )}
      </main>

      {screen === 'verdict' && (
        <footer className="kw-footer">
          <div className="kw-footer-btns">
            {isExtension && (
              <button type="button" className="kw-btn kw-btn-secondary" onClick={handleRescan} disabled={veritasBusy || phantomBusy}>
                Rescan
              </button>
            )}
            <button type="button" className="kw-btn kw-btn-wood" onClick={openDashboard}>
              Open Village Dashboard
            </button>
            {isExtension && (
              <button type="button" className="kw-btn kw-btn-secondary" onClick={handleExportPage}>
                Save .txt
              </button>
            )}
          </div>
        </footer>
      )}
    </div>
  );
}
