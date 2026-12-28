// While the student has the form, tell the isolated browser what they typed themselves, so
// that it can be hidden wherever the portal shows it later. Nothing here leaves the browser.
(function watch(now) {
  if (location.hostname === 'login.bufs.ac.kr') return;
  if (now) return window.bufsTypedNow?.();
  // A page can write itself anew, which takes its listeners away. Its root is another one then.
  if (window.bufsWatchesTyping && window.bufsWatchesTyping === document.documentElement) return;
  window.bufsWatchesTyping = document.documentElement;
  // What is typed into a box of the browser never stands in a place of the page.
  const ask = window.bufsAsks ??= window.prompt;
  window.prompt = (...words) => {
    const said = ask.apply(window, words);
    if (said) window.bufsTyped([said]);
    return said;
  };
  const start = new WeakMap();
  let touched = false;
  const places = () => [...document.querySelectorAll('textarea,input:not([type=hidden],[type=password],[type=checkbox],[type=radio],[type=button],[type=submit],[type=image],[type=file]),[contenteditable]'),
    // A whole document can be an editor too.
    ...(document.designMode === 'on' && document.body ? [document.body] : [])];
  const says = el => el.value ?? el.innerText;
  const remember = () => places().forEach(el => { if (!start.has(el)) start.set(el, says(el)); });
  // A search window can fill in a place without any typing, so every place is compared.
  const own = window.bufsTypedNow = () => places().filter(el => says(el) && says(el) !== (start.get(el) ?? el.defaultValue ?? '')).map(says);
  const tell = event => {
    if (!touched && ['pointerdown', 'keydown'].includes(event.type)) places().forEach(el => start.set(el, says(el)));
    // What stood there before the student touched the page came from the page itself.
    touched = true;
    // Half a word tells nothing yet.
    if (['pointerdown', 'input'].includes(event.type)) return;
    if (event.type === 'keydown' && event.key !== 'Enter') return;
    const typed = own();
    if (typed.length) window.bufsTyped(typed);
  };
  if (document.readyState === 'loading') addEventListener('DOMContentLoaded', remember);
  else remember();
  for (const event of ['pointerdown', 'input', 'change', 'click', 'submit', 'keydown', 'beforeunload', 'pagehide']) addEventListener(event, tell, true);
  new MutationObserver(() => watch()).observe(document, { childList: true });
})
