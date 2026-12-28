// Printing is switched off in this browser. While the student has the page, its own print button tells the browser instead,
// which makes a PDF for them. A window that prints itself usually closes right away, so it stays until that is done.
(() => {
  if (location.hostname === 'login.bufs.ac.kr' || window.bufsPrints) return;
  window.bufsPrints = true;
  window.print = () => {
    if (window.opener) window.close = () => {};
    window.bufsPrint();
  };
})()
