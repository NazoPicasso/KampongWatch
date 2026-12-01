// Tear down the old in-page "SCAN NOW / NOT NOW" toast if it is still in the DOM.
(() => {
  document.getElementById('kw-scan-prompt-root')?.remove();
})();
