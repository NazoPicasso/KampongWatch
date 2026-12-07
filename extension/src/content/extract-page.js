// Shared page-extraction logic for KampongWatch.
// Adapted from the "Sentinel POC" scraper: instead of handing the scanner a
// raw markup dump, we distil the live DOM into the signals scam detection
// actually uses —
//   • title   — document title
//   • text    — visible text, with script/style/nav/footer/chrome stripped
//                (cleaner than outerHTML: no markup splitting words apart, so
//                 phrase fingerprints like "enter your OTP" match reliably)
//   • images  — { src, alt } for every <img>  (also feeds Phantom, which can
//                deepfake-check images found on a page)
//   • html    — raw outerHTML, kept for *structural* fingerprints the visible
//                text loses: password inputs, hidden forms, insecure schemes
//
// ⚠ extractPageData() MUST stay 100% self-contained — no references to module
// scope, imports, or helper functions — because the background service worker
// injects it into arbitrary pages via chrome.scripting.executeScript({ func }),
// which serialises the function with Function.prototype.toString(). Any outer
// reference becomes undefined in the target page and throws. Keep all logic
// inline inside this one function.

export function extractPageData() {
  try {
    // Image tags: prefer the actually-rendered source, drop empties.
    const images = Array.from(document.querySelectorAll('img'))
      .map((img) => ({
        src: img.currentSrc || img.src || '',
        alt: img.alt || '',
        width: img.naturalWidth || img.width || 0,
        height: img.naturalHeight || img.height || 0,
      }))
      .filter((i) => i.src);

    // Clean visible text: clone the body, strip non-content elements, collapse
    // whitespace line-by-line.
    let text = '';
    if (document.body) {
      const clone = document.body.cloneNode(true);
      clone.querySelectorAll('script, style, noscript, nav, footer, iframe, svg')
        .forEach((el) => el.remove());
      const raw = clone.innerText || clone.textContent || '';
      text = raw
        .split('\n')
        .map((line) => line.trim())
        .filter((line) => line.length > 0)
        .join('\n')
        .slice(0, 20000); // cap payload — enough for scam phrasing, bounds message size
    }

    return {
      title: document.title || '',
      url: location.href,
      text,
      images,
      html: document.documentElement.outerHTML,
    };
  } catch (e) {
    // Never throw across the injection boundary — return a degraded result.
    return {
      title: document.title || '',
      url: location.href,
      text: '',
      images: [],
      html: '',
      error: String(e && e.message ? e.message : e),
    };
  }
}
