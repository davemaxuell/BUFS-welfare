// One action on the public portal landing page, before the sign-in view
// is displayed. BUFS creates the SSO request and its return state itself.
home => {
  if (location.origin !== 'https://m.bufs.ac.kr' || location.href !== home || window !== top) return false;
  const entry = document.querySelector('input#btnSSOLogin[type=submit]');
  if (!entry || entry.disabled || entry.getAttribute('value')?.trim() !== '통합로그인' ||
      document.querySelector('input[type=password]')) return false;
  const action = entry.getAttribute('formaction') || entry.form?.action || location.href;
  if (new URL(action, location.href).origin !== location.origin) return false;
  entry.click();
  return true;
}
