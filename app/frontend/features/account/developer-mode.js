'use strict';

/*
 * The switch for developer mode in the settings. On the owner's own computer it only changes what the page shows. A server with a
 * login for it says in the first tag of the page whether it is on here, with `data-developer`. There the switch asks for the login,
 * and while it is on, no limit of the day holds for this student. A hosted server without a login shows no switch.
 */
const DeveloperMode = (() => {
  // The other tabs of this browser belong to the same student, so they change together.
  const tabs = new BroadcastChannel('developer');

  const request = (method, body) => fetch('/api/me/developer', {
    method, headers: { 'content-type': 'application/json' }, body: body && JSON.stringify(body),
  });

  function toggle() {
    const on = state.mode === 'developer';
    if (root.dataset.developer) return on ? turnOff() : ask();
    setMode(on ? 'student' : 'developer');
    store.write('mode', state.mode);
  }

  /**
   * The window is on the page only while it is open. So nobody who just asks a question has a field for a password there, and what
   * was typed does not stay behind.
   */
  function ask() {
    $('#settings').hidePopover();
    $('#settings-toggle').focus({ preventScroll: true }); // the keyboard goes on there when the window closes
    if (signedOut()) return askToSignIn('signInForDeveloper');
    const dialog = $('#developer-window').content.firstElementChild.cloneNode(true);
    dialog.querySelector('form').addEventListener('submit', (event) => {
      event.preventDefault();
      turnOn(dialog);
    });
    dialog.querySelector('.profile-close').addEventListener('click', () => dialog.close());
    dialog.addEventListener('close', async () => {
      await Promise.allSettled(dialog.getAnimations().map((motion) => motion.finished));
      dialog.remove();
    });
    document.body.append(dialog);
    paintWords(words());
    dialog.showModal();
  }

  async function turnOn(dialog) {
    const login = dialog.querySelector('form');
    const button = login.querySelector('[type="submit"]');
    const failed = login.querySelector('[role="alert"]');
    button.disabled = true;
    setText(failed, '');
    let problem = 'developerFailed';
    try {
      const response = await request('POST', Object.fromEntries(new FormData(login)));
      if (response.ok) {
        tell(await response.json());
        if (!dialog.open) return; // the student has closed it in the meantime
        dialog.close();
        // The switch is there again, and shows that it is on.
        $('#settings').showPopover();
        return $('#developer-switch').focus({ preventScroll: true });
      }
      if (await wantsSignIn(response)) {
        dialog.close();
        render();
        return askToSignIn('signInForDeveloper');
      }
      problem = { 403: 'developerWrong', 429: 'developerTooMany' }[response.status] ?? problem;
    } catch {
    } finally {
      button.disabled = false;
    }
    setText(failed, words()[problem]);
    login.elements.password.focus();
    login.elements.password.select();
  }

  async function turnOff() {
    setMode('student'); // at once. What is left of the day comes with the answer.
    try {
      const response = await request('DELETE');
      if (response.ok) return tell(await response.json());
    } catch {}
    setMode('developer');
    setText($('#developer-hint'), words().developerStays);
  }

  function tell(answer) {
    tabs.postMessage(answer);
    show(answer);
  }

  /** What the server says after a change: whether it is on, what is left of the day, and until when a block holds. */
  function show({ on, left, blocked_until: blockedUntil }) {
    state.blockedUntil = blockedUntil ?? 0;
    // Whoever turned it on because of a limit can send the question now.
    if (on && Object.values(LIMIT_WORDS).includes(state.issue)) state.issue = '';
    DailyLimit.show(left);
    setMode(on ? 'developer' : 'student');
  }

  function start() {
    if (!root.dataset.developer) return;
    $('#developer-hint').dataset.t = 'developerHintLogin';
    tabs.onmessage = ({ data }) => show(data);
  }

  return { start, toggle };
})();
