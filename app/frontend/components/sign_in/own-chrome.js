'use strict';

/**
 * Signing in with the student's own Chrome instead of a private browser on the server. This page passes on what the server and our
 * extension say to each other, and keeps nothing of it.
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
   * A line to the server for one card. After a break it is opened again, until the session ends here or there.
   * @param {{hello?: () => object, heard: (message: any, line: WebSocket) => void, over: () => void}} ways `hello` adds to the first
   *   words on each new line, and `over` runs once at the end.
   */
  function connect(session, ways) {
    const { signal } = session.controller;
    const line = new WebSocket(location.origin.replace('http', 'ws') + '/api/portal/own-chrome');
    // The student has left. The page may be gone before the line is.
    const leave = () => { line.close(); ways.over(); };
    signal.addEventListener('abort', leave, { once: true });
    line.onopen = () => line.send(JSON.stringify({ proof: session.proof, ...ways.hello?.() }));
    line.onmessage = event => ways.heard(JSON.parse(event.data), line);
    line.onclose = ({ code }) => {
      signal.removeEventListener('abort', leave);
      if (signal.aborted) return;
      if (ENDED.includes(code)) ways.over();
      else setTimeout(() => signal.aborted || connect(session, ways), 1000);
    };
  }

  /**
   * For e-Class and the library. The server asks for one address after the other, until the session of the card ends.
   * @param {(asked: {op: string}) => void} onAsked Sees everything that the server asks for.
   */
  function carry(site, session, onAsked) {
    connect(session, {
      over: () => tell({ site, op: 'close' }),
      async heard({ id, ...asked }, line) {
        onAsked(asked);
        const { body = '', status = 0, link = '' } = await tell({ site, ...asked }) ?? {};
        for (let at = 0; at < body.length; at += PIECE) line.send(JSON.stringify({ id, body: body.slice(at, at + PIECE) }));
        line.send(JSON.stringify({ id, status, link }));
      },
    });
  }

  /**
   * For the student portal. Lends the server a window of this Chrome, until the session of the card ends. Every message has a number
   * and is kept until it has arrived, so a line that breaks in the middle of a form loses nothing.
   * @returns {() => void} Brings the window to the front.
   */
  function lend(session) {
    let port = null, open = null, sent = 0, seen = 0, waiting = [];
    function say(part) {
      const n = ++sent, text = JSON.stringify({ n, seen, ...part });
      waiting.push({ n, text });
      if (open?.readyState === WebSocket.OPEN) open.send(text);
    }
    function reach() {
      const made = port = chrome.runtime.connect(EXTENSION);
      made.onMessage.addListener(({ say: words, state }) => {
        if (state) return say({ state });
        // Never through the middle of a letter, which is two characters long for some.
        const pieces = words.match(new RegExp(`[^]{1,${PIECE}}`, 'gu'));
        pieces.forEach((piece, i) => say({ say: piece, more: i < pieces.length - 1 }));
      });
      // The extension was switched off, or another tab began a visit of its own.
      made.onDisconnect.addListener(() => {
        if (port !== made) return;
        port = null;
        say({ state: 'gone' });
      });
    }
    connect(session, {
      hello() {
        open = null;
        return { seen };
      },
      heard({ n, seen: arrived, ...message }, line) {
        waiting = waiting.filter(part => part.n > arrived);
        if (!n) { // Its first words only say what it has.
          open = line;
          for (const { text } of waiting) line.send(text);
        } else if (n === seen + 1) { // Any other one is here already.
          seen = n;
          if (message.look && !port) reach();
          port?.postMessage(message);
        }
      },
      over() {
        const made = port;
        port = null;
        made?.disconnect();
      },
    });
    return () => port?.postMessage({ show: true });
  }

  return {
    /** Whether the server lets students sign in this way. */
    offered: 'ownChrome' in document.documentElement.dataset,

    /** What the student has to do before they can sign in this way, if anything. The student portal needs an extension that `lends`. */
    async missing(t, lends = false) {
      if (matchMedia('(pointer: coarse)').matches) {
        return t('This feature requires Chrome with our extension on a computer.',
          '이 기능은 컴퓨터의 Chrome과 확장 프로그램이 필요해요.');
      }
      const found = await tell({ op: 'hello' });
      if (found?.status !== 200) return t('This needs our Chrome extension. Add it in Chrome on a computer, then reload this page.',
        'Chrome 확장 프로그램이 필요해요. 컴퓨터의 Chrome에 추가한 뒤 이 페이지를 새로고침해 주세요.');
      return lends && !found.lends ? t('A newer version of our Chrome extension is needed. Update it in Chrome, then reload this page.',
        'Chrome 확장 프로그램의 새 버전이 필요해요. Chrome에서 업데이트한 뒤 이 페이지를 새로고침해 주세요.') : '';
    },

    /** What a card says about the sign-in before it begins. */
    terms: t => t('You sign in on the real page, in a window of your own Chrome. Your password never reaches us. You stay signed in there, so sign out yourself on a shared computer.',
      '내 Chrome에 새로 열리는 실제 로그인 화면에서 로그인해요. 비밀번호는 저희에게 오지 않아요. Chrome에는 로그인된 채로 남으니, 함께 쓰는 컴퓨터라면 직접 로그아웃해 주세요.'),
    carry,
    lend,
  };
})();
