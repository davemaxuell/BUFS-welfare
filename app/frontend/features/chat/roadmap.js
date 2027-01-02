'use strict';

/**
 * The roadmap of an answer: the way to a goal, by semester and vacation. On a wide screen the periods stand side by side and each kind
 * of step has a row of its own. On a phone the same nodes follow one another from top to bottom (roadmap.css). The fields come from
 * `settle` in app/research/evidence/roadmap_check.py: `sources` holds places in the list of sources from 0, `needs` counts from 1.
 */
const Roadmap = (() => {
  const LANES = {
    courses: { icon: 'site-library', ko: '수업', en: 'Courses' },
    programmes: { icon: 'site-www', ko: '학교 프로그램', en: 'BUFS programmes' },
    skills: { icon: 'award', ko: '역량', en: 'Skills' },
    experience: { icon: 'career', ko: '경험', en: 'Experience' },
    applying: { icon: 'plane', ko: '지원', en: 'Applying' },
  };
  const PARTS = {
    winter: { months: [1, 2], ko: ['겨울방학', '1–2월'], en: ['Winter', 'vacation, Jan–Feb'] },
    spring: { months: [3, 6], ko: ['1학기', '3–6월'], en: ['Spring', 'semester, Mar–Jun'] },
    summer: { months: [7, 8], ko: ['여름방학', '7–8월'], en: ['Summer', 'vacation, Jul–Aug'] },
    fall: { months: [9, 12], ko: ['2학기', '9–12월'], en: ['Fall', 'semester, Sep–Dec'] },
  };
  const FITS = {
    enough: { icon: 'check', tone: 'positive', ko: '시간이 충분해요.', en: 'There is enough time.' },
    tight: { icon: 'warning', tone: 'warning', ko: '시간이 빠듯해요.', en: 'Time is tight.' },
    too_short: { icon: 'warning', tone: 'critical', ko: '시간이 모자라요.', en: 'Time is too short.' },
  };
  const MARKS = { done: { ko: '이미 했어요', en: 'Already done' }, no: { ko: '안 맞아요', en: 'Not for me' } };
  /** What each step is called in the chat box, in both languages. */
  const calls = new WeakMap();
  const say = (ko, en) => (state.lang === 'ko' ? ko : en);

  /** A named list, or nothing for an empty one. `name` is the class of the list. */
  function part(title, name, rows) {
    if (!rows.length) return null;
    return h('section', { className: 'road-part' }, h('h4', {}, title), h('ul', { className: name }, ...rows.map((row) => h('li', {}, ...[row].flat()))));
  }

  /** The pages behind an entry. Their words stand in the list of sources below the roadmap. */
  function links(entry, sources) {
    return entry.sources.flatMap((place, i) => {
      const { url, title } = sources[place];
      const href = AnswerView.safeHref(url);
      const name = title || url;
      return [i ? ', ' : null, href ? h('a', { href, target: '_blank', rel: 'noopener noreferrer' }, ...outward(name)) : name];
    });
  }

  function when({ due, usual }) {
    const day = (due ? dateWords.day(due) : usual && dateWords.plain(`2000-${usual}`, state.lang, '2000'))?.replaceAll(' ', '\u00a0');
    if (due) return say(`${day}까지`, `by ${day}`);
    return usual && say(`보통 ${day}쯤 마감`, `usually due around ${day}`);
  }

  const sentence = (mark, name, lang) => `${MARKS[mark][lang]}: ${name[lang]}.`;
  const sentences = (mark, name) => Object.keys(name).map((lang) => sentence(mark, name, lang));
  const markOf = (name) => Object.keys(MARKS).find((mark) => sentences(mark, name).some((said) => state.draft.includes(said)));

  /**
   * Writes a mark into the chat box or takes it out again. It is a sentence there and is kept nowhere else, so what the student changes
   * or deletes in the box counts at once. Nothing goes out until they send it.
   */
  function toggle(name, mark) {
    const before = markOf(name);
    let text = Skills.question(state.draft);
    for (const said of before ? sentences(before, name) : []) text = text.replace(`${said} `, '').replace(said, '');
    text = (mark === before ? '' : `${sentence(mark, name, state.lang)} `) + text.trimStart();
    input.value = text && `${Skills.ROADMAP[state.lang]} ${text}`;
    input.dispatchEvent(new Event('input', { bubbles: true }));
  }

  /** Brings the marks in line with the chat box. Only the `newest` roadmap has any, as long as a message can change it. */
  function paint(road, newest) {
    const live = newest && root.dataset.roadmap !== undefined;
    road.toggleAttribute('data-live', live);
    const steps = [...road.querySelectorAll('.road-step')];
    const marks = steps.map((box) => live && markOf(calls.get(box)));
    steps.forEach((box, i) => {
      box.toggleAttribute('data-marked', Boolean(marks[i]));
      setText(box.querySelector('.road-marked'), marks[i] ? MARKS[marks[i]][state.lang] : '');
      for (const button of box.querySelectorAll('[data-mark]')) button.setAttribute('aria-pressed', String(button.dataset.mark === marks[i]));
    });
    setText(road.querySelector('.road-told'), marks.some(Boolean) ? say('표시한 내용을 아래 입력창에 적었어요. 덧붙일 말이 있으면 쓰고 보내 주세요.',
      'Your marks are in the box below. Add anything you like, then send it.') : '');
  }

  const called = ({ year, part: name }, lang) => (lang === 'ko' ? `${year}년 ${PARTS[name].ko[0]}` : `${PARTS[name].en[0]} ${year}`);

  function step({ roadmap, sources }, entry, period) {
    const { icon: sign, [state.lang]: kind } = LANES[entry.lane];
    const own = !entry.sources.length;
    const day = when(entry);
    // Two steps can have the same title. Then the message says which of them it means.
    const alone = roadmap.periods.flatMap(({ items }) => items).filter(({ title }) => title === entry.title).length === 1;
    const name = Object.fromEntries(['ko', 'en'].map((lang) => [lang, alone ? entry.title : `${entry.title} (${called(period, lang)})`]));
    const buttons = Object.entries(MARKS).map(([mark, { [state.lang]: label }]) => {
      const button = h('button', { type: 'button', className: 'chip' }, label);
      button.dataset.mark = mark;
      button.addEventListener('click', () => toggle(name, mark));
      return button;
    });
    const gained = entry.needs.map((number) => roadmap.needs[number - 1].name).join(', ');
    const box = h('details', { className: 'road-step' },
      h('summary', {}, h('span', { className: 'road-title' }, entry.title), h('small', { className: 'road-kind' }, icon(sign), kind),
        h('small', { className: 'road-marked' }), day ? h('small', {}, day) : null, own ? h('small', {}, say('제안', 'Suggestion')) : null),
      h('div', { className: 'road-more' }, h('p', {}, entry.why),
        gained ? h('p', { className: 'road-note' }, say('갖추게 되는 것: ', 'Covers: '), gained) : null,
        h('p', { className: 'road-note' }, ...(own
          ? [say('출처가 없는 제안이에요. 나에게 맞는지 생각해 보세요.', 'A suggestion without a source. See if it suits you.')]
          : [say('출처: ', 'Source: '), ...links(entry, sources)])),
        entry.usual ? h('p', { className: 'road-note' }, say('정확한 날짜는 새 공지에서 확인하세요.', 'Check the exact day in the new notice.')) : null,
        h('div', { className: 'road-marks' }, ...buttons)));
    box.classList.toggle('road-suggested', own);
    calls.set(box, name);
    // On a wide screen an open step takes more room and can reach over the edge.
    box.addEventListener('toggle', () => box.open && box.scrollIntoView({ block: 'nearest', inline: 'nearest', behavior: uiMotion.scroll }));
    return box;
  }

  function stop(raw, period) {
    const { year, part: name, graduation, items } = period;
    const { months, [state.lang]: [, time] } = PARTS[name];
    const [thisYear, month] = AcademicCalendar.today().split('-').map(Number);
    const now = year === thisYear && months[0] <= month && month <= months[1];
    const dot = h('span', { className: 'road-dot' }, graduation ? icon('site-enter') : null);
    const tag = [now && say('지금', 'Now'), graduation && say('졸업', 'Graduation')].filter(Boolean).join(' · ');
    const box = h('section', { className: 'road-stop' }, h('h4', {}, dot, h('span', {}, called(period, state.lang)), ' ',
      h('small', {}, time), tag ? h('small', { className: 'road-tag badge' }, tag) : null));
    box.toggleAttribute('data-now', now);
    box.toggleAttribute('data-graduation', Boolean(graduation));
    for (const lane of Object.keys(LANES)) {
      const own = items.filter((entry) => entry.lane === lane);
      if (!own.length) continue;
      const row = h('div', { className: 'road-lane' }, ...own.map((entry) => step(raw, entry, period)));
      row.dataset.lane = lane;
      box.append(row);
    }
    return box;
  }

  /** The names of the rows on a wide screen. Each step says its own again, for a phone and for a screen reader. */
  function rows(periods) {
    const names = h('div', { className: 'road-names' });
    names.setAttribute('aria-hidden', 'true');
    for (const [lane, { [state.lang]: label, icon: sign }] of Object.entries(LANES)) {
      if (!periods.some(({ items }) => items.some((entry) => entry.lane === lane))) continue;
      const name = h('span', {}, icon(sign), label);
      name.dataset.lane = lane;
      names.append(name);
    }
    return names;
  }

  /** `raw` holds the fields of a finished answer. `paint` belongs to it and comes after it. */
  function render(raw) {
    const { roadmap, sources } = raw;
    const fit = FITS[roadmap.fit];
    const described = (name, text, entry) => [h('strong', {}, name), h('p', {}, text), h('p', { className: 'road-note' }, say('출처: ', 'Source: '), ...links(entry, sources))];
    const needs = (required) => roadmap.needs.filter((need) => need.required === required).map((need) => described(need.name, need.detail, need));
    const other = part(say('다른 선택지', 'Other options'), 'road-list', roadmap.more.map((offer) => described(offer.title, offer.what, offer)));
    return h('div', { className: 'roadmap' },
      h('h3', {}, roadmap.goal),
      roadmap.summary ? h('p', {}, roadmap.summary) : null,
      h('div', { className: `road-fit callout tone-${fit.tone}` }, icon(fit.icon), h('div', {},
        h('p', {}, h('strong', {}, fit[state.lang]), ' ', roadmap.reason),
        part(say('이런 길도 있어요', 'Other ways'), 'road-ways', roadmap.other_ways))),
      part(say('출발점', 'Where you start'), 'road-have', roadmap.have),
      h('div', { className: 'road-board' }, h('div', { className: 'road-grid' }, rows(roadmap.periods), ...roadmap.periods.map((period) => stop(raw, period)))),
      h('p', { className: 'road-told callout tone-informative', role: 'status' }),
      h('p', { className: 'road-note' }, say('과목과 프로그램은 해마다 바뀔 수 있어요. 신청할 때 다시 확인하세요.',
        'Courses and programmes can change every year. Check again when you register.')),
      part(say('이렇게 생각하고 짰어요. 다르면 알려 주세요.', 'What I assumed. Tell me if something is different.'), 'road-ways', roadmap.assumed),
      part(say('이 목표에 꼭 필요한 것', 'What this goal asks for'), 'road-list', needs(true)),
      part(say('있으면 좋은 것', 'What helps as well'), 'road-list', needs(false)),
      other,
      roadmap.note ? h('p', { className: 'road-note' }, roadmap.note) : null);
  }

  return { render, paint };
})();
