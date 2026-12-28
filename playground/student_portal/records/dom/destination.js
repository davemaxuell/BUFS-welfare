el => {
  if (el.tagName !== 'A' || !el.hasAttribute('href') || el.hasAttribute('download') ||
      el.hasAttribute('onclick') || el.closest('form')?.querySelector('input[type=password]')) return null;
  const href = el.getAttribute('href').trim();
  if (!href || href.startsWith('#')) return null;
  let u;
  try { u = new URL(el.href, location.href); } catch { return null; }
  if (u.origin !== location.origin || u.username || u.password || u.hash || u.href === location.href) return null;
  return u.href;
}
