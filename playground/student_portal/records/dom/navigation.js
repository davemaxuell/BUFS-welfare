// Used by both isolated readers. Only the browser retains destinations. A
// choice is resolved against the same menu, with the same links, at use time.
({ visible, bare }, menu, destination) => {
  const { name, enabled, available, menuHeading, panelFor } = menu;
  const empty = () => ({ kind: 'branches', options: [] });
  const controls = 'a,button,[role=button],[role=menuitem]';
  const fields = 'input,textarea,select,iframe,a,form,[contenteditable]';

  function distinct(options) {
    const seen = new Map();
    for (const option of options) {
      const key = bare(option.label);
      seen.set(key, seen.has(key) ? null : option);
    }
    return [...seen.values()].filter(Boolean).slice(0, 24);
  }

  // Panels can be inspected through a disclosure relationship without firing
  // a click on an ASP.NET form. Only that panel may be collapsed.
  function accessible(el, scope) {
    if (!enabled(el) || el.querySelector(fields)) return false;
    if (scope === document) return visible(el);
    for (let node = el; node && node !== scope; node = node.parentElement) {
      const css = getComputedStyle(node);
      if (css.display === 'none' || css.visibility !== 'visible' || css.opacity === '0') return false;
    }
    return true;
  }

  function branches(scope, group) {
    const found = [];
    for (const el of scope.querySelectorAll(controls)) {
      if (!accessible(el, scope) || el.matches('[onclick],[formaction],[download]')) continue;
      const panel = panelFor(el);
      const label = name(el);
      if (panel) {
        if (scope !== document && !scope.contains(panel)) continue;
      } else {
        // A hover may reveal a conventional menu. Never activate a link,
        // an unbound disclosure inside a form, or a submit control.
        if (scope !== document || el.closest('a[href],form') ||
            !(menuHeading(el) || (bare(label) === bare(group) && el.closest('nav,[role=navigation],[role=menubar]')))) continue;
      }
      if (!label || label.length > 48 || /[@:\p{N}\p{C}]/u.test(label)) continue;
      found.push({ label, el, panel });
    }
    return distinct(found);
  }

  function inspect({ group, title, path }, hover = false) {
    if (!available()) return { kind: 'expired', options: [] };
    let scope = document, hovered = false;
    for (const label of path) {
      const branch = branches(scope, group).find(item => item.label === label);
      if (!branch) return empty();
      if (branch.panel) scope = branch.panel;
      else {
        if (hover) branch.el.dispatchEvent(new MouseEvent('mouseover', { bubbles: true }));
        hovered = true;
        break;
      }
    }
    const choices = hovered ? [] : branches(scope, group);
    // Don't let an unrelated page shortcut shadow a collapsed report in
    // the named menu. If a disclosure is present, first enter its panel.
    const hasPanel = scope === document && choices.some(item => item.panel && bare(item.label) === bare(group));
    const links = hasPanel ? [] : [...scope.querySelectorAll('a[href]')].filter(el =>
      accessible(el, scope) && bare(name(el)) === bare(title));
    // An ambiguous name cannot select a destination. A narrower panel
    // may still establish uniqueness on a later observation.
    if (links.length === 1) {
      const url = destination(links[0]);
      if (url) return { kind: 'link', options: [{ label: title, url }] };
    }
    return { kind: 'branches', options: choices.map(({ label }) => ({ label })) };
  }

  // The portal lists every page in its menu, folded or not. An address found
  // there under exactly one destination needs no menu walk.
  function listed(address) {
    if (!available()) return null;
    const found = new Set([...document.querySelectorAll('a[href]')].map(destination)
      .filter(href => href && new URL(href).pathname.toLowerCase() === address.toLowerCase()));
    return found.size === 1 ? [...found][0] : null;
  }

  return { inspect, listed };
}
