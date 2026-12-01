export function verdictKey(url) {
  return `verdict:${url}`;
}

export function pageKey(url) {
  return `page:${url}`;
}

function consentKey(url) {
  return `consent:${url}`;
}

/** @returns {'accepted' | 'declined' | undefined} */
export async function getScanConsent(url) {
  const key = consentKey(url);
  return (await chrome.storage.session.get(key))[key];
}

export async function setScanConsent(url, value) {
  await chrome.storage.session.set({ [consentKey(url)]: value });
}
