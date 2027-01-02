'use strict';

/**
 * What the student portal card draws from an answer: lines of the portal, the places of a form, and what can be applied for now.
 * The words of the portal stay as it writes them. Where the assistant knows what they mean in the student's language, that stands first.
 *
 * @param {{h: Function, t: Function, line: Function, button: Function, field: Function}} ui
 */
window.recordParts = function ({ h, t, line, button, field }) {
  const MAX_LINE = 500, MAX_LONG = 4000, MAX_CHIPS = 6;
  const small = text => h('small', {}, text);
  const both = (words, means) => means && means !== words ? [means, ' ', small(words)] : [words];

  /** What stands in a form now. */
  const places = fields => h('ul', { className: 'record-form' }, ...fields.map(place => h('li', {},
    line('', place.label), h('strong', {}, place.value),
    place.copied ? small(t('Taken from your portal record', '학생포털 기록에서 가져왔어요')) : null)));

  /** Lines of the portal, in a table where it has one. */
  const laidOut = blocks => h('div', { className: 'record-listed' }, ...blocks.map(({ title, columns, rows }) => h('section', {},
    line('record-listed-title', title),
    columns.length ? h('div', { className: 'answer-table', role: 'region', tabIndex: 0, ariaLabel: title },
      h('table', {}, h('thead', {}, h('tr', {}, ...columns.map(name => h('th', { scope: 'col' }, name)))),
        h('tbody', {}, ...rows.map(cells => h('tr', {}, ...cells.map(text => h('td', {}, text)))))))
      : h('ul', {}, ...rows.map(([text]) => h('li', {}, text))))));

  /**
   * The places of a form that wait for an answer. What the student taps or types goes into the form as it is.
   * @param {(answers: {place: number, option?: number, text?: string}[]) => void} fill
   */
  function openPlaces(fields, fill) {
    const values = fields.map((place, i) => {
      const id = 'record-place-' + i;
      const label = h('span', {}, ...both(place.label, place.means));
      const options = place.options.map((words, option) => ({ words, option, means: place.options_mean?.[option] }))
        .filter(({ option }) => option !== place.blank);
      if (options.length && options.length <= MAX_CHIPS) {
        const group = h('fieldset', {}, h('legend', {}, label), h('div', { className: 'record-chips' },
          ...options.map(({ words, option, means }) => h('label', { className: 'record-chip' },
            h('input', { type: 'radio', name: id, value: String(option), checked: words === place.value }), h('span', { className: 'button chip' }, h('span', {}, ...both(words, means)))))));
        return { el: group, option: () => group.querySelector('input:checked')?.value };
      }
      if (options.length) {
        const list = h('select', { id }, h('option', { value: '' }, t('Choose one', '선택해 주세요')),
          ...options.map(({ words, option, means }) => h('option', { value: String(option), selected: words === place.value },
            means && means !== words ? `${means} (${words})` : words)));
        return { el: field(label, h('span', { className: 'select' }, list)), option: () => list.value };
      }
      const long = place.type === 'long';
      const most = long ? MAX_LONG : MAX_LINE;
      const text = h(long ? 'textarea' : 'input', {
        id, value: place.value, autocomplete: 'off', maxLength: Math.min(place.size || most, most), ...(long ? { rows: 3 } : { type: place.type || 'text' }),
      });
      return { el: field(label, text), text: () => text.value.trim() };
    });
    const given = () => values.flatMap(({ option, text }, place) => {
      const value = (option || text)();
      return value ? [{ place, ...(option ? { option: Number(value) } : { text: value }) }] : [];
    });
    const use = h('button', { id: 'record-fill', type: 'submit' }, t('Fill these in', '이대로 채워 주세요'));
    const form = h('form', { className: 'record-places', autocomplete: 'off' }, ...values.map(value => value.el),
      line('my-note', t('Leave anything open if you are not sure. You can also just tell me in the chat.', '잘 모르는 건 비워 두셔도 돼요. 대화로 편하게 말씀해 주셔도 돼요.')),
      h('div', { className: 'record-actions' }, use));
    form.oninput = () => { use.disabled = !given().length; };
    form.oninput();
    form.onsubmit = event => {
      event.preventDefault();
      if (given().length) fill(given());
    };
    // What they changed here and have not sent yet.
    form.written = () => answered(fields, given().filter(({ place, option, text }) => (text ?? fields[place].options[option]) !== fields[place].value));
    return form;
  }

  /** The student's answers as one message in the chat. */
  const answered = (fields, answers) => answers.map(({ place, option, text }) =>
    fields[place].label + ': ' + (text ?? fields[place].options[option])).join('\n');

  /** The name of a page, and the menu it stands in. */
  const named = report => {
    const path = report.path.split(' → ');
    return { name: t(report.en, path.pop()), menu: path.join(' → ') };
  };

  /** The application pages the assistant looked through. Those that are open come first, each with a way to begin. */
  function overview(pages, begin) {
    const each = pages.map((page, i) => ({ ...page, ...named(page.report), i }));
    const group = state => each.filter(page => page.state === state);
    const list = (found, label) => h('ul', { className: 'record-open' }, ...found.map(page => h('li', {},
      h('div', {}, h('strong', {}, page.name), page.line ? line('', page.line) : null),
      button('record-begin-' + page.i, label, () => begin(page.i), 'small'))));
    const open = group('open'), unsure = group('unsure'), closed = group('closed'), unread = group('unread');
    return h('div', { className: 'record-overview' },
      open.length ? list(open, t('Fill in together', '함께 작성하기'))
        : line('', t('I found nothing that is open for applications right now.', '지금 신청할 수 있는 곳은 찾지 못했어요.')),
      unsure.length ? h('section', {},
        line('record-listed-title', t('The page doesn’t say clearly whether it is open', '신청할 수 있는지 화면에 분명히 나와 있지 않아요')),
        list(unsure, t('Take a look together', '함께 살펴보기'))) : null,
      closed.length ? h('details', { className: 'record-closed' },
        h('summary', {}, t('Not open right now', '지금은 신청 기간이 아니에요') + ' · ' + closed.length),
        h('ul', {}, ...closed.map(page => h('li', {}, h('strong', {}, page.name), page.line ? line('', page.line) : null)))) : null,
      unread.length ? line('my-note', t('I couldn’t open these this time: ', '이번에는 열어 보지 못했어요: ') + unread.map(page => page.name).join(', ')) : null);
  }

  return { places, laidOut, openPlaces, answered, overview, named };
};
