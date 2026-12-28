// Called only for an explicitly requested, unloaded panel on the same browser page.
async (url, id, label) => {
  if (location.href !== url || !id) return null;
  const panel = () => document.getElementById(id);
  const text = el => (el.textContent.trim() || el.getAttribute('aria-label') || el.title || '')
    .replace(/\s+/g, ' ').trim().slice(0, 70);
  const matches = [...document.querySelectorAll('button[aria-controls],a[href^="#"]')].filter(el => {
    if (el.closest('form,[inert],[hidden]') || el.form || el.disabled || el.getAttribute('aria-disabled') === 'true'
        || !el.getClientRects().length || el.hasAttribute('download') || el.hasAttribute('target') || text(el) !== label) return false;
    if (el.tagName === 'A') return el.getAttribute('href') === '#' + id && el.href.split('#')[0] === url.split('#')[0];
    return el.type === 'button' && el.getAttribute('aria-controls') === id
      && (el.getAttribute('role') === 'tab' || el.getAttribute('aria-expanded') === 'false');
  });
  if (matches.length !== 1 || !panel() || document.querySelectorAll('#' + CSS.escape(id)).length !== 1) return null;
  const control = matches[0];
  const ready = target => target && target.getClientRects().length && target.getAttribute('aria-busy') !== 'true'
    && (target.innerText.trim() || target.querySelector('img,table,iframe'));
  if (!ready(panel()) && control.getAttribute('aria-selected') !== 'true'
      && panel().getAttribute('aria-busy') !== 'true') control.click();
  for (let n = 0; n < 30; n++) {
    if (location.href.split('#')[0] !== url.split('#')[0]) return null;
    const target = panel();
    if (ready(target)) return target.outerHTML;
    await new Promise(resolve => setTimeout(resolve, 50));
  }
  return null;
}
