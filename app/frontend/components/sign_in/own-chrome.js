'use strict';

/**
 * Signing in with the student's own Chrome instead of a private browser on the server. The server asks for one address after the
 * other. This page hands each one to our extension and sends back what it brings, and keeps nothing of it.
 */
const OwnChrome = (() => {
  // Chrome derives it from the key in app/extension/manifest.json.
  const EXTENSION = 'cagplnfhnhadmbhcajchnhnbplhkfogl';
  /** Characters of one message to the server, which takes only so much at once. */
  const PIECE = 2 ** 20;
  /** How the server ends a line. After any other end, the page opens it again. */
  const ENDED = [1000, 1008];

  /** What the extension answers. Null without an extension, and in a browser that has none. */
  const tell = message => new Promise(done => {
    if (!window.chrome?.runtime?.sendMessage) return done(null);
    chrome.runtime.sendMessage(EXTENSION, message, reply => done(chrome.runtime.lastError ? null : reply));
  });

  /**
   * Passes on what the server asks for one card, until its session ends.
   * @param {(asked: {op: string}) => void} onAsked Sees everything that the server asks for.
   */
  function carry(site, session, onAsked) {
    const { signal } = session.controller;
    const line = new WebSocket(location.origin.replace('http', 'ws') + '/api/portal/own-chrome');
    // The student has left, so nobody waits for a sign-in any more. The page may be gone before the line is.
    const leave = () => { line.close(); tell({ site, op: 'close' }); };
    signal.addEventListener('abort', leave, { once: true });
    line.onopen = () => line.send(JSON.stringify({ proof: session.proof }));
    line.onmessage = async event => {
      const { id, ...asked } = JSON.parse(event.data);
      onAsked(asked);
      const { body = '', status = 0, link = '' } = await tell({ site, ...asked }) ?? {};
      for (let at = 0; at < body.length; at += PIECE) line.send(JSON.stringify({ id, body: body.slice(at, at + PIECE) }));
      line.send(JSON.stringify({ id, status, link }));
    };
    line.onclose = ({ code }) => {
      signal.removeEventListener('abort', leave);
      if (signal.aborted) return;
      if (ENDED.includes(code)) tell({ site, op: 'close' });
      else setTimeout(() => signal.aborted || carry(site, session, onAsked), 1000);
    };
  }

  return {
    /** Whether the server lets students sign in this way. */
    offered: 'ownChrome' in document.documentElement.dataset,
    ready: async () => (await tell({ op: 'hello' }))?.status === 200,
    carry,
  };
})();
