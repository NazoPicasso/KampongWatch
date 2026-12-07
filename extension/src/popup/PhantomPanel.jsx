import React, { useMemo, useState } from 'react';

function riskPill(risk, suspicious) {
  if (risk === 'HIGH' || suspicious) return 'scam';
  if (risk === 'MEDIUM') return 'warn';
  return 'safe';
}

function photoLabel(row) {
  if (row.alt) return row.alt;
  if (!row.src) return 'Photo';
  try {
    return new URL(row.src).pathname.split('/').pop() || 'Photo';
  } catch {
    return 'Photo';
  }
}

function rowStatusLabel(row) {
  if (row.status === 'error') return 'Error';
  if (row.status === 'skipped') {
    if (row.skip_reason === 'no_face_detected') return 'No face';
    if (row.skip_reason === 'image_too_small') return 'Too small';
    return 'Skipped';
  }
  if (row.is_suspicious) return 'Suspicious';
  return 'Looks real';
}

function ImageDetail({ row }) {
  if (row.status === 'error') {
    return <p className="kw-claim-detail-muted">{row.error || 'Phantom could not analyse this photo.'}</p>;
  }
  if (row.status === 'skipped') {
    const reason = {
      no_face_detected: 'No usable face detected — deepfake check skipped.',
      image_too_small: 'Image too small for reliable face detection.',
      unsupported_url_scheme: 'Only http(s) image URLs can be checked.',
      demo_mode: 'Demo mode — connect the Phantom API to run real checks.',
    }[row.skip_reason] || 'Skipped.';
    return <p className="kw-claim-detail-muted">{reason}</p>;
  }

  const conf = row.confidence_score != null ? Math.round(row.confidence_score * 100) : null;
  return (
    <div className="kw-claim-detail">
      {row.alt && <p className="kw-claim-detail-text">{row.alt}</p>}
      <div className="kw-claim-detail-metrics">
        <span>Risk: <strong>{row.risk_level || '—'}</strong></span>
        {conf != null && <span>Confidence: <strong>{conf}%</strong></span>}
        <span>Faces: <strong>{row.face_count || 1}</strong></span>
      </div>
      {(row.detection_signals || []).length > 0 && (
        <ul className="kw-phantom-signals">
          {row.detection_signals.map((s, i) => (
            <li key={i}>{s}</li>
          ))}
        </ul>
      )}
      {row.model_reasoning && (
        <p className="kw-claim-detail-reason">{row.model_reasoning}</p>
      )}
      {row.src && (
        <p className="kw-claim-detail-sub">
          <a href={row.src} target="_blank" rel="noopener noreferrer">View image</a>
        </p>
      )}
    </div>
  );
}

export default function PhantomPanel({ phantom, busy = false }) {
  const [expanded, setExpanded] = useState(null);
  const rows = useMemo(() => phantom?.results || [], [phantom]);

  if (!phantom) return null;

  if (phantom.status === 'NO_IMAGES') {
    return (
      <section className="kw-section kw-section-phantom">
        <header className="kw-section-head">
          <span className="kw-section-icon">👤</span>
          <span>Phantom deepfake check</span>
        </header>
        <p className="kw-section-empty">{phantom.message || 'No photos on this page to check.'}</p>
      </section>
    );
  }

  const suspiciousCount = rows.filter((r) => r.is_suspicious).length;
  const faceCount = rows.filter((r) => r.has_face && r.status === 'success').length;
  const skippedCount = rows.filter((r) => r.status === 'skipped').length;

  return (
    <section className="kw-section kw-section-phantom">
      <header className="kw-section-head">
        <span className="kw-section-icon">👤</span>
        <span>Phantom deepfake check</span>
        {busy && <span className="kw-pill kw-pill-live">Live</span>}
        {!busy && phantom.status === 'OFFLINE' && (
          <span className="kw-pill kw-pill-warn">API offline</span>
        )}
      </header>

      {phantom.status === 'SCANNING' && (
        <div className="kw-veritas-progress">
          <div className="kw-progress-track kw-progress-indeterminate">
            <span className="kw-progress-fill kw-progress-fill-indeterminate" />
          </div>
          <p className="kw-progress-label">
            Checking {phantom.images_found} photo{phantom.images_found === 1 ? '' : 's'} for faces…
          </p>
        </div>
      )}

      {phantom.status === 'DONE' && (
        <div className="kw-stat-row">
          <div className="kw-stat">
            <span className="kw-stat-val">{phantom.images_found ?? rows.length}</span>
            <span className="kw-stat-lbl">photos</span>
          </div>
          <div className="kw-stat">
            <span className="kw-stat-val">{faceCount}</span>
            <span className="kw-stat-lbl">with faces</span>
          </div>
          <div className="kw-stat">
            <span className="kw-stat-val">{suspiciousCount}</span>
            <span className="kw-stat-lbl">flagged</span>
          </div>
        </div>
      )}

      {rows.length > 0 && (
        <div className="kw-claims-table-wrap">
          <table className="kw-claims-table">
            <thead>
              <tr>
                <th>#</th>
                <th>Status</th>
                <th>Photo</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row, i) => {
                const idx = i + 1;
                const open = expanded === idx;
                const pill = row.status === 'success'
                  ? riskPill(row.risk_level, row.is_suspicious)
                  : row.status === 'error' ? 'warn' : 'safe';
                const label = busy && phantom.status === 'SCANNING'
                  ? 'Queued'
                  : rowStatusLabel(row);
                const thumb = row.src;
                return (
                  <React.Fragment key={row.src || idx}>
                    <tr
                      className={`kw-claims-row${open ? ' is-open' : ''}${busy && phantom.status === 'SCANNING' ? ' is-checking' : ''}`}
                      onClick={() => setExpanded(open ? null : idx)}
                    >
                      <td>{idx}</td>
                      <td>
                        <span className={`kw-pill kw-pill-${pill}`}>{label}</span>
                      </td>
                      <td className="kw-td-claim">
                        <div className="kw-phantom-thumb-row">
                          {thumb && (
                            <img
                              className="kw-phantom-thumb"
                              src={thumb}
                              alt=""
                              loading="lazy"
                              referrerPolicy="no-referrer"
                            />
                          )}
                          <span className="kw-claim-snippet">{photoLabel(row)}</span>
                        </div>
                      </td>
                    </tr>
                    {open && (
                      <tr className="kw-claims-detail-row">
                        <td colSpan={3}>
                          <ImageDetail row={row} />
                        </td>
                      </tr>
                    )}
                  </React.Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {phantom.status === 'DONE' && skippedCount > 0 && faceCount === 0 && (
        <p className="kw-section-note">
          Photos without a detectable face are skipped — Phantom only validates portraits.
        </p>
      )}
    </section>
  );
}
