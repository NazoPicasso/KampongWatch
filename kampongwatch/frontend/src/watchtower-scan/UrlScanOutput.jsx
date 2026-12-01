import React from 'react';
import VeritasPanel from './VeritasPanel.jsx';
import './watchtower-scan.css';

function hostOf(url = '') {
  try {
    return new URL(url).hostname.replace(/^www\./, '');
  } catch {
    return url;
  }
}

export default function UrlScanOutput({ loading, url, veritas, veritasBusy }) {
  const showPanel = loading || veritas || veritasBusy;

  if (!showPanel) return null;

  if (loading && !veritas) {
    return (
      <div className="wt-scan-output kw-scanning">
        <div className="kw-spinner" />
        <div className="kw-scanning-text">Veritas is checking…</div>
        <div className="kw-scanning-sub">Fetching the page and verifying claims</div>
        {url && <div className="kw-scanning-host">{hostOf(url)}</div>}
      </div>
    );
  }

  return (
    <div className="wt-scan-output kw-panel-stack">
      <VeritasPanel veritas={veritas} busy={veritasBusy} />
    </div>
  );
}
