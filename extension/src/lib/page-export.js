// Format extracted page data for download (Sentinel POC-style export bundle).

export function safeFilename(title = 'page') {
  return `${String(title).replace(/[^a-z0-9]+/gi, '_').replace(/^_|_$/g, '').toLowerCase() || 'page'}`;
}

/** Plain-text report matching the Sentinel POC layout. */
export function formatScrapedText({ title = '', url = '', text = '', images = [] }) {
  let out = `=== SCRAPED DATA FOR: ${title || 'untitled'} ===\n`;
  out += `URL: ${url}\n\n`;
  out += `--- IMAGE TAGS FOUND (${images.length}) ---\n`;
  images.forEach((img, i) => {
    out += `[${i + 1}] Src: ${img.src} | Alt: ${img.alt || 'No Alt Text'}\n`;
  });
  out += `\n--- PAGE TEXT CONTENT ---\n`;
  out += text || '(no visible text extracted)';
  return out;
}

export function triggerDownload(filename, blob) {
  const url = URL.createObjectURL(blob);
  return new Promise((resolve, reject) => {
    chrome.downloads.download({ url, filename, saveAs: true }, (id) => {
      if (chrome.runtime.lastError) {
        URL.revokeObjectURL(url);
        reject(new Error(chrome.runtime.lastError.message));
        return;
      }
      resolve(id);
    });
  });
}
