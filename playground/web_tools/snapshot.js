(() => {
  const words = (s, n) => (s || '').replace(/\s+/g, ' ').trim().slice(0, n);
  const shown = (el) => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 1 && r.height > 1 && s.display !== 'none' && s.visibility !== 'hidden' && Number(s.opacity) > 0;
  };
  // Scripts and styles are dropped to keep the transfer small; JSON-LD stays because it carries dates.
  const serialize = (doc) => {
    const copy = doc.documentElement.cloneNode(true);
    // Preserve CSS-only visibility before removing styles. Never change the live page.
    const controls = doc.querySelectorAll('a[href^="#"],[aria-controls]');
    if (controls.length) {
      const targets = new Set([...controls].map(c => c.getAttribute('aria-controls') || c.getAttribute('href')?.slice(1)));
      for (const element of copy.querySelectorAll('[id]')) {
        if (!targets.has(element.id)) continue;
        const original = doc.getElementById(element.id);
        if (original && doc.defaultView?.getComputedStyle(original).display === 'none') element.setAttribute('hidden', '');
      }
    }
    // A responsive picture can display a different file from the img's fallback src.
    const images = copy.querySelectorAll('img');
    for (const [i, img] of [...doc.images].entries()) {
      if (img.currentSrc && img.currentSrc !== img.src && /^https?:/i.test(img.currentSrc)) {
        images[i].setAttribute('src', img.currentSrc);
        images[i].removeAttribute('data-src');
      }
    }
    for (const el of copy.querySelectorAll('script:not([type="application/ld+json"]), style, link[rel="stylesheet"]')) el.remove();
    return copy.outerHTML;
  };
  // A same-origin frame reports where it is now, which differs from its src once the user or agent navigated inside it.
  const frames = [...document.querySelectorAll('iframe, frame')].map((f) => {
    let html = null, url = f.src || '';
    try {
      const doc = f.contentDocument;
      if (doc && doc.documentElement) {
        html = serialize(doc);
        if (doc.URL && doc.URL !== 'about:blank') url = doc.URL;
      }
    } catch (e) {}
    return { url, title: f.title || f.name || '', visible: shown(f), html };
  });
  const selector = (el) => {
    const path = [];
    for (let e = el; e && e.nodeType === 1 && e !== document.body; e = e.parentElement) {
      if (e.id) { path.unshift('#' + CSS.escape(e.id)); break; }
      const same = [...(e.parentElement ? e.parentElement.children : [])].filter((c) => c.tagName === e.tagName);
      path.unshift(e.tagName.toLowerCase() + (same.length > 1 ? `:nth-of-type(${same.indexOf(e) + 1})` : ''));
    }
    return path.join(' > ');
  };
  // An overlay is the outermost positioned layer (or dialog) under a sample point that covers part of the view
  // but holds less than half of the page's text.
  const vw = innerWidth, vh = innerHeight;
  const pageText = (document.body && document.body.innerText || '').length || 1;
  const layers = new Set(document.querySelectorAll('dialog[open], [role=dialog], [role=alertdialog], [aria-modal=true]'));
  for (const x of [0.25, 0.5, 0.75]) for (const y of [0.25, 0.5, 0.75]) {
    let layer = null;
    for (let e = document.elementFromPoint(vw * x, vh * y); e && e !== document.body && e !== document.documentElement; e = e.parentElement) {
      const s = getComputedStyle(e);
      if ((s.position === 'fixed' || s.position === 'absolute') && Number(s.zIndex) > 0) layer = e;
    }
    if (layer) layers.add(layer);
  }
  const overlays = [...layers].filter((el) => {
    if (!shown(el)) return false;
    const r = el.getBoundingClientRect();
    const area = Math.max(0, Math.min(r.right, vw) - Math.max(r.left, 0)) * Math.max(0, Math.min(r.bottom, vh) - Math.max(r.top, 0));
    return area >= vw * vh * 0.04 && (el.innerText || '').length < pageText / 2;
  }).filter((el, _, all) => !all.some((other) => other !== el && other.contains(el))).map((el) => ({
    text: words(el.innerText, 300),
    controls: [...el.querySelectorAll('button, a, [role=button], label, input[type=button], input[type=submit]')]
      .filter(shown).map((c) => words(c.innerText || c.value || c.getAttribute('aria-label') || c.title, 40))
      .filter(Boolean).slice(0, 8),
    selector: selector(el),
  }));
  const nav = performance.getEntriesByType('navigation')[0];
  return {
    url: location.href,
    title: document.title,
    charset: document.characterSet,
    status: nav && nav.responseStatus ? nav.responseStatus : null,
    html: serialize(document),
    frames,
    overlays,
  };
})()
