'use strict';

/**
 * Below an answer that stayed incomplete: whom the student can ask about the rest, and a Korean message for it.
 *
 *   AskOffice.render(result.raw.ask)   (features/chat/turns.js, buildCard)
 *
 * The office, the room and the number come from the university's own guide. Everything here is drawn as plain text. Without a
 * contact only the link to that guide is left.
 */
const AskOffice = (() => {
  const TEXT = {
    ko: {
      title: '담당 부서에 물어보세요',
      point: '확인하지 못한 내용',
      task: '담당 업무',
      place: '위치',
      call: (phone) => `전화 걸기 ${phone}`,
      say: '이렇게 물어보세요',
      how: '전화로 말하거나 창구에서 보여 주세요.',
      fill: '[이름]과 [학번]은 직접 채워 주세요.',
      meaning: '메시지 뜻',
      copy: '메시지 복사',
      copied: '복사했어요',
      failed: '복사하지 못했어요',
      checked: (day) => `학교 기관안내에서 ${day}에 확인했어요.`,
      source: '기관안내에서 보기',
      guide: '기관안내에서 담당 부서의 전화번호와 위치를 찾을 수 있어요.',
      open: '기관안내 열기',
    },
    en: {
      title: 'Ask the office in charge',
      point: 'Not confirmed',
      task: 'Handles',
      place: 'Where',
      call: (phone) => `Call ${phone}`,
      say: 'What you can say',
      how: 'Say it on the phone or show it at the desk.',
      fill: 'Put your name in place of [이름] and your student number in place of [학번].',
      meaning: 'What it means',
      copy: 'Copy message',
      copied: 'Copied',
      failed: 'Could not copy',
      checked: (day) => `Checked in the university’s office guide on ${day}.`,
      source: 'See it in the guide',
      guide: 'The university’s office guide lists the phone number and room of every office. It is in Korean.',
      open: 'Open the office guide',
    },
  };

  const outside = (address, text) => {
    const href = AnswerView.safeHref(address);
    return href ? h('a', { href, target: '_blank', rel: 'noopener noreferrer' }, ...outward(text)) : null;
  };

  function copyButton(message, t) {
    const label = h('span', {}, t.copy);
    const button = h('button', { type: 'button', className: 'office-copy' }, icon('copy'), label);
    const status = h('span', { className: 'visually-hidden' });
    status.setAttribute('role', 'status');
    let timer = 0;
    button.addEventListener('click', async () => {
      const done = await writeClipboard(message).then(() => true, () => false);
      setIcon(button, done ? 'i-check' : 'i-copy');
      setText(label, done ? t.copied : t.failed);
      setText(status, label.textContent);
      clearTimeout(timer);
      timer = setTimeout(() => {
        setIcon(button, 'i-copy');
        setText(label, t.copy);
        setText(status, '');
      }, COPY_NOTE_MS[done ? 'copied' : 'failed']);
    });
    return h('div', { className: 'office-actions' }, button, status);
  }

  function render(ask) {
    const t = TEXT[state.lang];
    const box = h('section', { className: 'ask-office card' }, h('h3', {}, t.title));
    if (!ask.phone) {
      box.append(h('p', {}, t.guide), h('p', {}, outside(ask.guide, t.open)));
      return box;
    }
    const call = h('a', { className: 'office-call button solid', href: 'tel:' + ask.phone.replace(/\D/g, '') }, ask.phone);
    call.setAttribute('aria-label', t.call(ask.phone));
    const facts = [[t.place, ask.place], [t.task, ask.task]].filter(([, text]) => text);
    box.append(
      h('p', { className: 'office-point callout tone-warning' }, h('span', {}, t.point), ' ', ask.point),
      h('div', { className: 'office-who' }, h('strong', { lang: 'ko' }, ask.office), call),
      h('dl', {}, ...facts.flatMap(([name, text]) => [h('dt', {}, name), h('dd', { lang: 'ko' }, text)])),
    );
    if (ask.message) {
      box.append(
        h('h4', {}, t.say),
        h('blockquote', { lang: 'ko' }, ask.message),
        ask.meaning ? h('p', { className: 'office-meaning' }, h('span', {}, t.meaning), ' ', ask.meaning) : '',
        h('p', { className: 'office-note' }, /\[(이름|학번)\]/.test(ask.message) ? `${t.how} ${t.fill}` : t.how),
        copyButton(ask.message, t),
      );
    }
    const day = dayText(state.lang, localDay(ask.checked), { year: 'numeric', month: 'short', day: 'numeric' });
    const link = outside(ask.url, t.source);
    box.append(h('p', { className: 'office-note' }, t.checked(day), ' ', link));
    return box;
  }

  return { render };
})();
