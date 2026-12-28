// Bound once in the verified portal document. Only a fixed state can leave
// this closure. Never follow a new document, frame, login or account panel.
({ signedOut }, find) => {
  let control = find();
  if (!control?.isConnected) return null;
  const body = document.body, parent = control.parentElement;
  const before = control.previousSibling, after = control.nextSibling;
  const panel = parent.closest('header,[role=banner],ul,ol,[role=group]') || parent;
  let candidate = null, stopped = '';
  const anchored = !panel.matches('body,form,main') && body.contains(panel);

  // A control may be removed and reinserted in two render passes. A change
  // elsewhere in the surrounding account panel rules out rebinding. Inspect
  // node relationships only, never identity text, input values or cookies.
  if (anchored) {
    const changes = new MutationObserver(records => {
      for (const change of records) {
        if (control.contains(change.target)) continue;
        if (change.target === parent && change.type === 'childList' &&
            change.previousSibling === before && change.nextSibling === after &&
            change.addedNodes.length <= 1 && change.removedNodes.length <= 1 &&
            [...change.addedNodes, ...change.removedNodes].every(node => node.isEqualNode(control))) continue;
        stopped = 'unconfirmed';
        changes.disconnect();
        break;
      }
    });
    changes.observe(panel, { childList: true, subtree: true, characterData: true });
  }

  return () => {
    if (stopped) return stopped;
    if (location.origin !== 'https://m.bufs.ac.kr' || document.body !== body ||
        !body.contains(panel) || !panel.contains(parent)) return stopped = 'unconfirmed';
    if (signedOut()) return stopped = 'signed_out';
    const live = find();
    if (!live) { candidate = null; return 'uncertain'; }
    if (live === control && control.parentElement === parent) return 'verified';
    if (!anchored || control.isConnected || live.parentElement !== parent ||
        live.previousSibling !== before || live.nextSibling !== after ||
        !live.isEqualNode(control)) return stopped = 'unconfirmed';
    // A replacement must survive another independent probe before a read.
    if (live !== candidate) { candidate = live; return 'uncertain'; }
    control = live;
    candidate = null;
    return 'verified';
  };
}
