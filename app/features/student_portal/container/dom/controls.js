// Bound locally to each portal reader. Never modify the live DOM or read
// the value of a field.
() => {
  const bare = value => (value || '').normalize('NFC').replace(/\s/g, '');
  const excluded = '[hidden],[inert],[aria-hidden=true]';
  const visible = el => !el.closest(excluded) &&
    el.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true });

  // Icon fonts render their glyph names as text. Drop decorative subtrees,
  // not words from the caption. Preserve text inside ordinary nested spans.
  const decoration = 'svg,script,style,template,input,select,textarea,.material-icons,' +
    '[class*="material-icons-"],[class*="material-symbols-"]';
  function text(node) {
    if (node.nodeType === Node.TEXT_NODE) return node.data;
    if (node.nodeType !== Node.ELEMENT_NODE || node.matches(excluded + ',' + decoration)) return '';
    const css = getComputedStyle(node);
    if (css.display === 'none' || css.visibility !== 'visible' || css.opacity === '0') return '';
    return Array.from(node.childNodes, text).join('');
  }

  function label(el) {
    return text(el).normalize('NFC').replace(/\s+/g, ' ').trim();
  }
  // The portal's own header names the student. The caller hides these wherever they appear.
  const own = () => [document.querySelector('#divMember .name'), document.querySelector('[id="lbl학번S"]')]
    .map(el => (el?.textContent || '').normalize('NFC').replace(/\s+/g, ' ').trim()).filter(s => s.length > 1);
  const signedOut = () => [...document.querySelectorAll('input[type=password],#btnSSOLogin')].some(visible);

  // A page can draw a box of its own in place of a drop-down and hide the real one. The box stands right beside it
  // and can be used, and it names the real one, calls itself a list, or reads like one of its entries.
  const operated = 'a,button,input,[tabindex],[role=combobox],[role=listbox],[role=button]';
  const whole = 'table,tr,td,th,form,fieldset,select,iframe,[type=radio],[type=checkbox],[contenteditable]';
  function face(el) {
    if (!el.matches('select') || visible(el)) return null;
    const wrap = el.parentElement;
    if (!wrap) return null;
    const alone = wrap.querySelectorAll('select,input,textarea').length === 1;
    const laid = !el.closest(excluded) && el.checkVisibility({ checkVisibilityCSS: true });
    const mentions = value => {
      const at = value.indexOf(el.id);
      return at >= 0 && !/[A-Za-z0-9]/.test((value[at - 1] || ' ') + (value[at + el.id.length] || ' '));
    };
    const names = n => el.id && ['id', 'data-id', 'aria-controls', 'aria-owns', 'aria-labelledby'].some(a => mentions(n.getAttribute(a) || ''));
    const draws = box => {
      if (!box || !visible(box) || box.matches('input,select,textarea,label')) return false;
      // Whatever has places of its own is a part of the form, even if the chosen words stand in it too.
      if (box.matches(whole) || box.querySelector(whole)) return false;
      const inside = [box, ...box.querySelectorAll('*')], shows = bare(label(box));
      if (!laid && !inside.some(n => n.matches(operated)) && !wrap.matches('[tabindex],[role=combobox],[role=listbox]')) return false;
      return inside.some(n => names(n) || n.matches('[role=combobox],[role=listbox],[aria-haspopup=listbox]')) ||
        (shows !== '' && !inside.some(n => n.matches('input,textarea') && visible(n)) && [...el.options].some(o => bare(o.text) === shows));
    };
    const before = el.previousElementSibling;
    // A box that follows another hidden drop-down belongs to that one.
    const taken = before?.previousElementSibling?.matches('select') && !visible(before.previousElementSibling);
    return [el.nextElementSibling, taken ? null : before, alone ? wrap.nextElementSibling : null].find(draws) || null;
  }
  return { bare, label, visible, signedOut, own, face };
}
