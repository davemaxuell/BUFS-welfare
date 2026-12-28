({ visible, label, bare, signedOut }) => () => {
  if (location.origin !== 'https://m.bufs.ac.kr' || signedOut()) return null;
  for (const el of document.querySelectorAll('a,button,[role=button],input[type=button],input[type=submit],input[type=image]')) {
    if (!visible(el) || el.matches(':disabled,[aria-disabled=true]')) continue;
    // ASP.NET renders many buttons as inputs. Only their static button
    // captions qualify. Never read a text, password or hidden field.
    const caption = el.matches('input[type=submit],input[type=button]') ? el.getAttribute('value') : null;
    const image = el.querySelector('img[alt]');
    const labels = [label(el), el.title, el.getAttribute('aria-label'), image && visible(image) ? image.alt : '', el.alt, caption];
    if (labels.some(s => ['로그아웃','통합로그아웃','logout','signout'].includes(bare(s).toLowerCase()))) return el;
  }
  return null;
}
