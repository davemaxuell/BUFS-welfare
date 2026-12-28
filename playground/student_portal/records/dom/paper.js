// Lays out one document for printing, without the page around it. Only the print layout changes, so the page on the
// screen stays as it is. Calling it without a frame prints the document of the page itself.
({ visible }) => ({ frame, undo }) => {
  const outer = document, doc = frame ? frame.contentDocument : document;
  const docs = new Set([outer, doc]);
  if (undo) {
    for (const each of docs) {
      each?.querySelectorAll('[data-bufs-paper]').forEach(el => el.removeAttribute('data-bufs-paper'));
      each?.querySelectorAll('style[data-bufs-print]').forEach(el => el.remove());
    }
    return null;
  }
  if (!doc?.body) return null;
  // The sheet is the box around all the words. A box further out counts too when it draws something else, such as a seal
  // beside them, but never one that holds the viewer's own buttons.
  const tools = 'button,input,select,textarea,[class*=toolbar],[role=toolbar]';
  let sheet = null;
  const texts = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT);
  for (let n; (n = texts.nextNode());) {
    const el = n.parentElement;
    if (!n.data.trim() || el.closest('script,style,' + tools) || !visible(el)) continue;
    sheet ??= el;
    while (!sheet.contains(el)) sheet = sheet.parentElement;
  }
  if (!sheet) return null;
  const plain = el => ![...el.querySelectorAll(tools)].some(visible);
  const draws = (up, inner) => getComputedStyle(up).backgroundImage !== 'none' ||
    [...up.children].some(el => el !== inner && visible(el) && el.getBoundingClientRect().width && el.getBoundingClientRect().height);
  for (let inner = sheet, up = sheet.parentElement; inner !== doc.body && plain(up); inner = up, up = up.parentElement) {
    if (draws(up, inner)) sheet = up;
  }
  const root = sheet === doc.body ? doc.documentElement : sheet;
  const box = sheet.getBoundingClientRect();
  const width = Math.ceil(Math.max(root.scrollWidth, box.width)), height = Math.ceil(Math.max(sheet.scrollHeight, box.height));
  const size = `width:${width}px!important;height:${height}px!important;`;
  const flat = 'margin:0!important;border:0!important;max-width:none!important;max-height:none!important;min-width:0!important;min-height:0!important;' +
    'transform:none!important;float:none!important;overflow:visible!important;';
  const mark = el => {
    el.setAttribute('data-bufs-paper', 'sheet');
    for (let up = el.parentElement; up && up !== el.ownerDocument.documentElement; up = up.parentElement) {
      up.setAttribute('data-bufs-paper', getComputedStyle(up).position === 'static' ? 'way' : 'way placed');
    }
  };
  mark(sheet);
  if (frame) mark(frame);
  for (const each of docs) {
    const style = each.createElement('style');
    style.setAttribute('data-bufs-print', '');
    const placed = getComputedStyle(each === doc ? sheet : frame).position === 'static' ? '' : 'position:relative!important;inset:auto!important;';
    style.textContent = `@media print{
      @page{margin:0}
      html{scrollbar-width:none!important}
      html,body{margin:0!important;padding:0!important;background:#fff!important}
      *{-webkit-print-color-adjust:exact!important}
      [data-bufs-paper~=way]{display:block!important;padding:0!important;width:auto!important;height:auto!important;visibility:visible!important;${flat}}
      [data-bufs-paper~=placed]{position:relative!important;inset:auto!important}
      [data-bufs-paper~=way]>:not([data-bufs-paper],style){display:none!important}
      [data-bufs-paper=sheet]{display:block!important;visibility:visible!important;${flat}${size}${placed}}
      [data-bufs-paper=sheet] :is(${tools}){visibility:hidden!important}
    }`;
    (each.head || each.documentElement).append(style);
  }
  return { width, height };
}
