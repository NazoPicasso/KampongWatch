import React from 'react';

export const DASHBOARD_URL = 'http://localhost:5173';

const isExtension = typeof chrome !== 'undefined' && !!chrome.tabs;

export function openDashboard() {
  if (isExtension) {
    chrome.tabs.create({ url: DASHBOARD_URL });
    return;
  }
  window.open(DASHBOARD_URL, '_blank', 'noopener,noreferrer');
}

export default function DashboardLink() {
  return (
    <section className="kw-section kw-section-dashboard">
      <button type="button" className="kw-btn kw-btn-wood kw-dashboard-btn" onClick={openDashboard}>
        Open Village Dashboard
      </button>
    </section>
  );
}
