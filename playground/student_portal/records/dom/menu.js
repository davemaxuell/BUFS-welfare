({ visible, label, bare, signedOut }) => {
  const available = () => location.origin === 'https://m.bufs.ac.kr' && !signedOut();
  const enabled = el => !el.matches(':disabled,[aria-disabled=true]') &&
    !el.closest('[inert],[hidden],[aria-hidden=true],[contenteditable]');
  const name = el => label(el) || el.getAttribute('aria-label')?.trim() || '';
  const unique = items => items.length === 1 ? items[0] : null;

  // Read a disclosure's own panel without clicking the toggle or submitting
  // the portal's wrapping form. Never interpret a page-supplied CSS selector.
  function panelFor(el) {
    if (!el.matches('[aria-expanded]') || el.matches('[onclick],[formaction],[download]')) return null;
    const target = el.dataset.bsTarget || el.dataset.target;
    const controls = el.getAttribute('aria-controls');
    const id = controls || (target?.startsWith('#') && target.slice(1));
    if (!id || /[\s#]/.test(id) || (target && target !== '#' + id)) return null;
    if (!controls && (el.dataset.bsToggle || el.dataset.toggle) !== 'collapse') return null;
    if (el.hasAttribute('href') && !['#', '#' + id].includes(el.getAttribute('href'))) return null;
    if (el.matches('button') && el.type !== 'button') return null;
    const panel = unique([...document.querySelectorAll('#' + CSS.escape(id))]);
    return panel && !panel.contains(el) && !el.contains(panel) && el.closest('form') === panel.closest('form')
      ? panel : null;
  }

  const menuHeading = el => el.closest('nav,[role=navigation],[role=menubar]') &&
    el.matches('[aria-expanded],[aria-haspopup=menu],[aria-haspopup=true]') && !el.closest('a[href]');

  function headings(suggested) {
    const entries = new Map();
    for (const el of document.querySelectorAll('a,button,[role=button],[role=menuitem]')) {
      if (!visible(el) || !enabled(el) || el.querySelector('input,textarea,select,iframe,a,form')) continue;
      const panel = panelFor(el);
      if (!panel && (el.closest('form') || (suggested && !menuHeading(el)))) continue;
      const text = name(el);
      if (!text || (suggested && (text.length > 48 || /[@:\p{N}\p{C}]/u.test(text)))) continue;
      const key = bare(text);
      entries.set(key, entries.has(key) ? null : { el, panel, text });
    }
    return entries;
  }

  function groups(current) {
    if (!available()) return [];
    return [...headings(true).values()].filter(item => item && bare(item.text) !== bare(current))
      .slice(0, 24).map(item => item.text);
  }

  function hoverTarget({ group, suggested }) {
    if (!available()) return null;
    const item = headings(suggested).get(bare(group));
    return item && !item.panel ? item.el : null;
  }

  function report({ group, title, suggested }) {
    if (!available()) return null;
    const item = headings(suggested).get(bare(group));
    if (item === null || (suggested && !item)) return null;
    const panel = item?.panel;
    const collapsed = panel && item.el.getAttribute('aria-expanded') === 'false';
    const links = [...(panel || document).querySelectorAll('a[href]')].filter(el => {
      if (!enabled(el) || (!collapsed && !visible(el))) return false;
      // Only the associated panel may be collapsed. Do not revive a hidden
      // or disabled entry inside it, or search unrelated hidden menus.
      if (collapsed) {
        for (let node = el; node && node !== panel; node = node.parentElement) {
          const css = getComputedStyle(node);
          if (css.display === 'none' || css.visibility !== 'visible' || css.opacity === '0') return false;
        }
      }
      return bare(name(el)) === bare(title);
    });
    return unique(links);
  }
  return { groups, hoverTarget, report, available, enabled, name, menuHeading, panelFor };
}
