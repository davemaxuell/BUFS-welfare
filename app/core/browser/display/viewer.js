/*! noVNC 1.7.0 · MPL-2.0 · see /static/components/sign_in/portal-display.LICENSE.txt */
// Private view of the browser, isolated from the chat composer and saved messages.
// noVNC shows the picture and carries the keys and the pointer. No field of the page is replicated here.
import RFB from '@novnc/novnc';
import { touch } from './touch.js';
import { typing } from './typing.js';

const display = document.getElementById('display');
const status = document.getElementById('status');
const message = status.querySelector('span');
const retry = status.querySelector('button');
const tools = document.getElementById('tools');
const bubble = document.getElementById('open-text');
let socket, screen, hand, active = false, tries = 0;
// How much room the page has. The browser in the container takes this size, so that the picture is not scaled.
const room = () => [[innerWidth, 320, 1280], [innerHeight, 240, 1000]].map(([size, least, most]) => Math.min(Math.max(Math.round(size), least), most));
function stop() {
  hand?.finish();
  active = false;
  tools.hidden = true;
  screen?.disconnect();
  socket?.close();
  display.replaceChildren();
}
window.addEventListener('pagehide', stop);

function attach(event) {
  if (event.source !== parent || event.origin !== location.origin || event.data?.type !== 'attach') return;
  window.removeEventListener('message', attach);
  const { proof, step, form, language } = event.data;
  const t = (en, ko) => language === 'ko' ? ko : en;
  document.documentElement.lang = language;
  retry.textContent = t('Reconnect display', '화면 다시 연결');
  const field = setUp(form, t);
  const byFinger = matchMedia('(pointer: coarse)').matches;
  function start() {
    stop();
    active = true;
    status.hidden = false;
    retry.hidden = true;
    message.textContent = form ? t('Connecting to your page…', '화면에 연결하고 있어요…')
      : t('Connecting to the sign-in page…', '로그인 화면에 연결하고 있어요…');
    const url = new URL('/api/portal/display', location.origin);
    url.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
    const ws = socket = new WebSocket(url);
    ws.binaryType = 'arraybuffer';
    ws.addEventListener('open', () => {
      if (!active || socket !== ws) return;
      told = String(room());
      ws.send(JSON.stringify({ proof, step, ...form && { room: room() } }));
      screen = new RFB(display, ws, { shared: false });
      screen.scaleViewport = true;
      screen.resizeSession = false;
      screen.addEventListener('connect', () => {
        if (active && socket === ws) {
          status.hidden = true;
          // Clicking the picture moves the focus to the unseen field instead, see setUp.
          screen.focusOnClick = !form;
          if (!form) screen.focus();
          // The picture can be ready long after its window. By then the keys can belong to something else there.
          else if (!byFinger && parent.document.activeElement === frameElement) field.focus({ preventScroll: true });
          setTimeout(() => { if (socket === ws) tries = 0; }, 10000);
          tools.hidden = !byFinger;
          if (byFinger) field.hidden = false;
        }
      });
    });
    ws.addEventListener('close', () => {
      if (!active || socket !== ws) return;
      display.replaceChildren();
      status.hidden = false;
      // A phone loses the line whenever it changes networks or was put away. The page of the student is still there.
      if (form && tries < 3) {
        message.textContent = t('Reconnecting…', '다시 연결하고 있어요…');
        return setTimeout(() => { if (active && socket === ws) start(); }, 700 * ++tries);
      }
      message.textContent = t('The display closed. Checking your session…', '화면이 닫혀 로그인 상태를 확인하고 있어요…');
      setTimeout(() => {
        if (!active || socket !== ws) return;
        message.textContent = form ? t('If you still need the page, reconnect the display.', '화면이 더 필요하면 다시 연결해 주세요.')
          : t('If you still need to sign in, reconnect the display.', '아직 로그인하지 않았다면 화면을 다시 연결하세요.');
        retry.hidden = false;
      }, 3500);
    });
  }
  let told, turning;
  if (form) window.addEventListener('resize', () => {
    clearTimeout(turning);
    turning = setTimeout(() => {
      if (!active || socket?.readyState !== WebSocket.OPEN || told === String(room())) return;
      told = String(room());
      socket.send(JSON.stringify({ room: room() }));
    }, 350);
  });
  retry.onclick = start;
  if (form) window.addEventListener('online', () => { if (active && !retry.hidden) start(); });
  start();
}

// `form` stands for any page that the student uses themselves. It is always typed through an unseen field. The sign-in page keeps
// the plain keys of the picture, where no input method and no password manager can reach. Only a phone needs a field there too, or
// it shows no keyboard, and that one is masked.
function setUp(form, t) {
  const field = document.getElementById(form ? 'typing' : 'secret');
  const canvas = () => display.querySelector('canvas');
  hand = typing(field, bubble, (symbol, down) => screen?.sendKey(symbol, null, down));

  // The field stands where the student last pressed, so their browser scrolls that place clear of the keyboard.
  function place(x, y) {
    hand.finish();
    for (const el of [field, bubble]) {
      el.style.left = `${Math.max(0, Math.min(x, innerWidth - 60))}px`;
      el.style.top = `${Math.max(0, Math.min(y, innerHeight - 24))}px`;
    }
    bubble.classList.remove('away');
  }
  // After Tab or Enter the place is unknown, so an open syllable shows at the edge.
  field.addEventListener('moved', () => bubble.classList.add('away'));
  if (form) {
    // The way in for the Tab key, because the picture itself takes none.
    field.tabIndex = 0;
    display.addEventListener('mousedown', event => {
      if (event.target !== canvas()) return;
      place(event.clientX, event.clientY);
      field.focus({ preventScroll: true });
    }, true);
  }

  // Without a finger on the screen there is no masked field, so nothing can offer to fill it in.
  function fingers() {
    tools.hidden = field.hidden = false;
  }
  field.setAttribute('aria-label', form ? t('Typing goes to the page', '화면 속 페이지에 입력') : t('Typing goes to the sign-in page', '로그인 화면에 입력'));

  let looks = [], told = false;
  const settle = () => looks.splice(0).forEach(clearTimeout);
  // Chromium says with its pointer whether the place under it takes text. Nothing on the page is read for this.
  // Some displays only ever show an arrow. There the button opens the keyboard, and no tap closes it.
  function answer(focus) {
    const text = onText();
    told ||= text;
    if (text) focus();
    else if (told && document.activeElement === field) field.blur();
  }
  touch(display, {
    scale: () => (canvas()?.getBoundingClientRect().width || 1) / (canvas()?.width || 1),
    began(x, y) {
      settle();
      // An open syllable belongs to the place it was begun in, so it goes before the press does.
      hand.finish();
      // Move there first, so that the pointer has often changed by the time the finger is up.
      canvas()?.dispatchEvent(new MouseEvent('mousemove', { clientX: x, clientY: y, bubbles: true }));
    },
    tapped(x, y) {
      fingers();
      place(x, y);
      const focus = () => document.activeElement === field || field.focus();
      // iPhones open the keyboard only during the tap itself. The later looks are for a pointer that was still on its way.
      answer(focus);
      looks = [150, 400, 900].map(wait => setTimeout(() => answer(focus), wait));
    },
  });
  // The keyboard has opened: the place must stay in sight, also where the browser does not see to it.
  parent.visualViewport?.addEventListener('resize', () => {
    if (document.activeElement !== field) return;
    // Where the window has become lower with it, a place below its new edge would pull the whole picture out of sight.
    for (const el of [field, bubble]) el.style.top = `${Math.max(0, Math.min(parseFloat(el.style.top) || 0, innerHeight - 24))}px`;
    document.scrollingElement.scrollTop = 0;
    field.scrollIntoView({ block: 'center', behavior: 'smooth' });
  });

  const [keyboard, paste] = tools.children;
  keyboard.setAttribute('aria-label', keyboard.title = t('Keyboard', '키보드'));
  paste.setAttribute('aria-label', paste.title = t('Paste', '붙여넣기'));
  paste.hidden = !form || !navigator.clipboard?.readText;
  // A press on a button must not take the keyboard away.
  tools.addEventListener('pointerdown', event => event.preventDefault());
  tools.addEventListener('mousedown', event => event.preventDefault());
  keyboard.onclick = () => {
    settle();
    if (document.activeElement === field) field.blur();
    else field.focus();
  };
  paste.onclick = async () => {
    const text = await navigator.clipboard.readText().catch(() => '');
    if (active && text) hand.paste(text);
  };
  return field;
}

// The pointer for text is an upright bar with its spot in the middle. An arrow or a hand has its spot at the tip.
function onText() {
  const { rgbaPixels: dots, w, h, hotx, hoty } = screen?._cursorImage ?? {};
  let left = w, right = -1, top = h, bottom = -1;
  for (let i = 0; i < w * h; i++) {
    if (!dots[4 * i + 3]) continue;
    left = Math.min(left, i % w);
    right = Math.max(right, i % w);
    top = Math.min(top, Math.floor(i / w));
    bottom = Math.floor(i / w);
  }
  const wide = right - left + 1, tall = bottom - top + 1;
  return right >= 0 && tall > 1.5 * wide && Math.abs(hotx - (left + right) / 2) < 3 && Math.abs(hoty - (top + bottom) / 2) < tall / 4;
}

if (parent !== window && window.isSecureContext) {
  window.addEventListener('message', attach);
  parent.postMessage('bufs-display-ready', location.origin);
}
