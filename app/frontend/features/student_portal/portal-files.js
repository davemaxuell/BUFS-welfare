'use strict';

// The student's own files, on a line of their own to the isolated browser. A file goes only into the BUFS page that asked
// for it, and a document of the portal comes only here. Nothing is read, saved or sent to the assistant on the way.
window.openPortalFiles = function ({ h, t, button, line }, auth, { want = false } = {}) {
  const PIECE = 65536, MOST = 10, MEGABYTE = 1024 * 1024, LIMIT = 50 * MEGABYTE;
  const box = h('div', { className: 'record-files callout', hidden: true });
  box.setAttribute('role', 'status');
  let socket, ask = 0, asked = {}, given = '', paper = null, waiting = false, saved = '', tries = 0, left = false;
  const show = (...parts) => { box.replaceChildren(...parts); box.hidden = !parts.length; };
  const say = words => show(line('', words));
  const preparing = () => { waiting = true; say(t('Preparing your document…', '문서를 PDF로 준비하고 있어요…')); };
  const tell = message => socket.send(JSON.stringify(message));

  async function give(number, files) {
    if (!files.length) return;
    if (files.length > MOST || files.reduce((sum, file) => sum + file.size, 0) > LIMIT) {
      return request(number, t('Choose up to 10 files, 50 MB together.', '파일은 10개, 모두 합쳐 50MB까지 넣을 수 있어요.'));
    }
    const all = files.reduce((sum, file) => sum + file.size, 0), names = files.map(file => file.name).join(', ');
    const progress = h('progress', { max: all || 1, value: 0 });
    show(line('', t('Putting your file into the page…', '파일을 페이지에 넣고 있어요…')), progress);
    try {
      tell({ give: number, files: files.map(file => ({ name: file.name, size: file.size })) });
      for (const file of files) {
        for (let at = 0; at < file.size; at += PIECE) {
          const piece = await file.slice(at, at + PIECE).arrayBuffer();
          while (socket.bufferedAmount > MEGABYTE) await new Promise(resolve => setTimeout(resolve, 20));
          if (ask !== number || socket.readyState !== WebSocket.OPEN) return;
          socket.send(piece);
          progress.value += piece.byteLength;
        }
      }
      given = names;
    } catch {
      say(t('I couldn’t read that file. Press the file button on the page again.', '파일을 읽지 못했어요. 페이지의 파일 버튼을 다시 눌러 주세요.'));
      socket.close();
    }
  }

  function request(number, problem) {
    const { many, kinds } = asked;
    const input = h('input', { type: 'file', multiple: many, accept: kinds, hidden: true, onchange: () => give(number, [...input.files]) });
    const none = () => { ask = 0; show(); tell({ give: number, files: [] }); };
    show(line('', problem || t('The page is asking for a file. It goes only into this BUFS page, and the assistant can’t read it. The page may send it as soon as you choose it.',
      '페이지가 파일을 요청했어요. 고른 파일은 이 BUFS 페이지에만 들어가고 AI는 읽지 않아요. 고르자마자 전송되는 페이지도 있어요.')),
    input, h('div', { className: 'record-actions' },
      button('record-file', many ? t('Choose files', '파일 고르기 (여러 개 가능)') : t('Choose a file', '파일 고르기'), () => input.click(), 'solid'),
      button('record-file-none', t('Not now', '취소'), none, 'ghost')));
    box.scrollIntoView({ block: 'nearest' });
    // They have just pressed the file button of the page, so their own files open without a second press where the browser allows it.
    if (!problem && navigator.userActivation?.isActive) input.click();
  }

  function offer(name, pieces) {
    if (saved) URL.revokeObjectURL(saved);
    // Whatever the portal calls it, the browser may only save it, never open it as a page of ours.
    saved = URL.createObjectURL(new Blob(pieces, { type: 'application/octet-stream' }));
    show(line('', t('Your document is ready. It holds personal details, so save it only on your own device.',
      '문서가 준비됐어요. 개인정보가 들어 있으니 본인 기기에만 저장해 주세요.')),
    h('a', { id: 'record-paper-save', className: 'button solid', href: saved, download: name }, t('Save ', '저장하기 · ') + name));
    box.scrollIntoView({ block: 'nearest' });
  }

  function heard(event) {
    if (typeof event.data !== 'string') {
      if (!paper) return;
      paper.pieces.push(event.data);
      paper.left -= event.data.byteLength;
      if (paper.left <= 0) { offer(paper.name, paper.pieces); paper = null; waiting = false; if (want) socket.close(); }
      return;
    }
    const message = JSON.parse(event.data);
    if ('ask' in message) {
      ask = message.ask;
      asked = message;
      if (ask) request(ask);
      else show();
    } else if ('given' in message) {
      ask = 0;
      say(message.ok ? t(`Added: ${given}. Check that the page shows it.`, `파일을 넣었어요 · ${given}. 페이지에 파일 이름이 보이는지 확인해 주세요.`)
        : t('The page didn’t take the file. Press its file button again.', '페이지에 파일을 넣지 못했어요. 페이지의 파일 버튼을 다시 눌러 주세요.'));
    } else if (message.paper === null) preparing();
    else if (message.paper) paper = { name: message.name, left: message.paper, pieces: [] };
    else {
      waiting = false;
      say(t('I couldn’t make a complete copy of this document. You can save it in the BUFS portal.', '문서를 끝까지 저장하지 못했어요. 학생포털에서 직접 저장해 주세요.'));
      if (want) socket.close();
    }
  }

  function connect() {
    const url = new URL('/api/portal/files', location.origin);
    url.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
    const own = socket = new WebSocket(url);
    let heardAny = false, since = Infinity;
    own.binaryType = 'arraybuffer';
    own.addEventListener('open', () => {
      since = Date.now();
      own.send(JSON.stringify(auth()));
      if (want) tell({ want: 'paper' });
    });
    own.addEventListener('message', event => { heardAny = true; heard(event); });
    own.addEventListener('close', () => {
      if (left) return;
      ask = 0;
      if (want && !heardAny && ++tries < 5) return setTimeout(again, 1000);
      if (paper || waiting) {
        paper = null;
        waiting = false;
        say(t('The connection closed before the document arrived. Please try again.', '문서를 받기 전에 연결이 끊겼어요. 다시 눌러 주세요.'));
      } else if (box.querySelector('#record-file, progress')) show();
      // The page can ask for a file for as long as the student has it, however long their network was gone.
      if (Date.now() - since > 10000) tries = 0;
      if (!want) setTimeout(again, Math.min(1500 * ++tries, 10000));
    });
  }
  const again = () => { if (!left && box.isConnected) connect(); };
  if (want) preparing();
  connect();
  box.leave = () => {
    left = true;
    socket.close();
    if (saved) URL.revokeObjectURL(saved);
  };
  return box;
};
