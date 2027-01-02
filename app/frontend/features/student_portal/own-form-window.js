'use strict';

/**
 * The row in the chat card for a page of the portal that the student has to themselves in a window of their own Chrome. It stands
 * for `formWindow`, which draws such a page inside ours, and is used in the same way.
 *
 * @param {{h: Function, t: Function}} ui
 * @param {object} page What `formWindow` gets too. Whatever stands beside the page there is left out, because this window has only
 *   the page itself.
 * @param {(wanted: boolean) => void} front Brings the window to the front. `wanted` says that the student has asked for it.
 */
window.ownFormWindow = function ({ h, t }, { title, done, row }, front) {
  const button = (id, text, onclick, className) => h('button', { id, type: 'button', className, onclick }, text);
  const beside = h('span', {}, row.words);
  beside.setAttribute('role', 'status');
  // The end of the connection, once that is not far any more.
  let end = '';

  function tell(text, urgent = false) {
    beside.textContent = text;
    beside.classList.toggle('form-window-unsent', urgent);
  }
  const card = h('div', { className: 'form-card' },
    h('p', {}, h('strong', {}, title), beside),
    button('record-sent', done.label, done.run, 'ghost'),
    button('record-window', row.open, () => { tell(end || row.words); front(true); }, 'primary'));

  return {
    card,
    show: (wanted = false) => front(wanted),
    /** Something the student should know before they go back to the page. */
    remind: text => tell(text, true),
    ending(minutes) {
      const text = minutes ? t(`This connection ends in about ${minutes} min. Your window stays open, but I can’t check the result after that.`,
        `이 연결은 약 ${minutes}분 뒤에 끝나요. 창은 그대로 남지만, 그 뒤에는 결과를 확인해 드릴 수 없어요.`) : '';
      if (text === end) return;
      end = text;
      tell(end || row.words);
    },
    drop() {},
  };
};
