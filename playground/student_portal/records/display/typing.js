// Typing with the student's own keyboard. A real but unseen field takes what their input method makes, as any field would,
// and only finished text goes on to the display as key symbols. A syllable in the making is shown beside the place.
const KEYS = {
  Backspace: 0xff08, Tab: 0xff09, Enter: 0xff0d, Escape: 0xff1b, Delete: 0xffff, Home: 0xff50, ArrowLeft: 0xff51,
  ArrowUp: 0xff52, ArrowRight: 0xff53, ArrowDown: 0xff54, PageUp: 0xff55, PageDown: 0xff56, End: 0xff57,
};
const SHIFT = 0xffe1, CONTROL = 0xffe3;
// Korean input methods do nothing of their own with these, others pick a word with them.
const MOVES = ['Tab', 'Home', 'End', 'ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'PageUp', 'PageDown'];
const EDITS = ['Backspace', 'Delete', 'Home', 'End', 'ArrowLeft', 'ArrowRight'];
// A phone reports Backspace only when there is something to delete.
const PAD = '\u200b'.repeat(8);
const LONGEST_PASTE = 4000;

export function typing(field, bubble, press) {
  // What the field held when the display was last brought in line with it.
  let sent = PAD, composing = false, composes = false;
  const secret = field.type === 'password';

  function tap(symbol, ...around) {
    for (const held of around) press(held, true);
    press(symbol, true);
    press(symbol, false);
    for (const held of around) press(held, false);
  }
  function type(text) {
    // A line break in pasted text would press Enter, which sends a form with one line to its place. It becomes a space.
    for (const letter of text.normalize('NFC').replace(/[\p{Cc}\u2028\u2029]+/gu, ' ').replaceAll('\u200b', '')) {
      const code = letter.codePointAt(0);
      tap(code < 0x100 ? code : 0x01000000 + code);
    }
  }
  function show(text) {
    bubble.hidden = secret || !text;
    bubble.textContent = secret ? '' : text;
  }
  function clear() {
    composing = false;
    field.value = sent = PAD;
    show('');
  }
  // Brings the display in line with the field, except for the last `open` letters, which can still change.
  function follow(open = 0) {
    const now = [...field.value], before = [...sent];
    let same = 0;
    while (same < now.length && same < before.length && now[same] === before[same]) same++;
    for (let i = same; i < before.length; i++) tap(KEYS.Backspace);
    const ready = Math.max(same, now.length - open);
    type(now.slice(same, ready).join(''));
    sent = now.slice(0, ready).join('');
    show(now.slice(ready).join(''));
  }
  // Whatever is still open is finished first, so that it lands before a key, a click or the end.
  function finish() {
    follow();
    clear();
  }

  field.addEventListener('compositionstart', () => { composing = composes = true; });
  field.addEventListener('compositionend', () => {
    composing = false;
    follow();
  });
  field.addEventListener('beforeinput', event => {
    if (event.inputType === 'insertLineBreak' || event.inputType === 'insertParagraph') {
      event.preventDefault();
      finish();
      tap(KEYS.Enter);
    } else if (event.inputType.startsWith('history')) event.preventDefault();
  });
  field.addEventListener('input', event => {
    if (secret) {
      // Only single keys of the student. Whatever a password manager or a correction puts there is thrown away.
      if (event.isTrusted && /^(insertText|deleteContent)/.test(event.inputType || '')) follow();
      clear();
      return;
    }
    if (composing || event.isComposing) return follow(Infinity);
    // iPhones build a syllable without saying so, by replacing the last letter. It stays open until something follows it.
    const last = field.value.slice(-1);
    follow(!composes && event.data?.length === 1 && /\p{Script=Hangul}/u.test(last) ? 1 : 0);
    if (field.value.length > 200 || field.value.length < 5) clear();
  });
  // A key that was already down when the field took the focus is not meant for the page, such as a long Enter on the button that
  // opened the window. It could send a form.
  const down = new Set();
  field.addEventListener('keydown', event => {
    if (!event.repeat) down.add(event.code);
    else if (!down.has(event.code)) return event.preventDefault();
    // The input method has this key. What it makes of it arrives as text.
    const korean = MOVES.includes(event.key) && /^\p{Script=Hangul}+$/u.test(bubble.textContent);
    if ((event.isComposing || event.keyCode === 229) && !korean) return;
    const symbol = KEYS[event.key];
    const command = (event.ctrlKey || event.metaKey) && !event.getModifierState('AltGraph');
    if (symbol) {
      // Deleting inside an open syllable is up to the input method.
      if (event.key === 'Backspace' && !bubble.hidden && !command) return;
      event.preventDefault();
      if (event.altKey || command && !EDITS.includes(event.key)) return;
      finish();
      tap(symbol, ...command ? [CONTROL] : [], ...event.shiftKey ? [SHIFT] : []);
      if (event.key === 'Tab' || event.key === 'Enter') field.dispatchEvent(new Event('moved'));
    } else if (command) {
      const letter = /^[a-z]$/i.test(event.key) ? event.key.toLowerCase() : event.code.replace('Key', '').toLowerCase();
      if ('azy'.includes(letter)) {
        event.preventDefault();
        finish();
        tap(letter.charCodeAt(0), CONTROL, ...event.shiftKey ? [SHIFT] : []);
      }
    }
  });
  function paste(text) {
    finish();
    type(text.trim().slice(0, LONGEST_PASTE));
  }
  field.addEventListener('paste', event => {
    event.preventDefault();
    if (!secret) paste(event.clipboardData.getData('text/plain'));
  });
  for (const other of ['copy', 'cut', 'drop', 'dragover']) field.addEventListener(other, event => event.preventDefault());
  field.addEventListener('blur', () => {
    finish();
    down.clear();
  });
  field.addEventListener('focus', () => field.setSelectionRange(field.value.length, field.value.length));
  clear();
  return { finish, paste };
}
