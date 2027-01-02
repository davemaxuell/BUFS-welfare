'use strict';

// ───────────────────────────────────────────── what an answer was based on

/** The profile window's own chips for a field, so its choices and their words are listed once. */
const profileChips = (field) => [...document.querySelectorAll(`#profile [data-chip="${field}"]`)];
const chipKey = (chip) => chip.dataset.t ?? chip.querySelector('[data-t]')?.dataset.t;

function detailWord(field, value, t) {
  if (Array.isArray(value)) return value.map((one) => detailWord(field, one, t)).join(', ');
  if (field === 'entry_year') return t.enteredIn(value);
  if (field === 'expected_graduation' && /^\d{4}-(02|08)$/.test(String(value))) {
    const [year, month] = String(value).split('-');
    return state.lang === 'ko' ? `${year}년 ${Number(month)}월` : `${month === '02' ? 'Feb' : 'Aug'} ${year}`;
  }
  if (field === 'note') return t.profileNoteUsed;
  const chip = profileChips(field).find((choice) => choice.value === value);
  if (chip) return t[chipKey(chip)];
  return PICKS[field]?.options.find((option) => [option.value, option.ko, option.en].includes(value))?.[state.lang] ?? String(value);
}

/** The line under an answer that names the profile details it used. It opens the profile, where a wrong one can be put right. */
function buildBasis(turn, t) {
  const used = Object.entries(turn.goal?.profile_used ?? {});
  if (!used.length) return null;
  const text = t.basedOn(used.map(([field, value]) => detailWord(field, value, t)).join(' · '));
  const line = h('button', { type: 'button', className: 'answer-basis small ghost' }, icon('person'), h('span', {}, text));
  line.setAttribute('aria-haspopup', 'dialog');
  line.setAttribute('aria-label', `${text}. ${t.openProfile}`);
  line.addEventListener('click', openProfile);
  return line;
}

const given = (value) => value !== null && value.length !== 0;
const lacks = (profile, field) => {
  if (given(profile[field])) return false;
  if (['nationality', 'visa_type'].includes(field)) return profile.student_group === 'international';
  if (field === 'commute_mode') return profile.housing === 'commuting';
  return true;
};

/**
 * Under the newest answer: the missing profile details that would make it more exact, each with its choices. A choice is
 * saved to the profile, and once none is missing the question is asked again. `picked` is the field being saved.
 * @typedef {{root: HTMLElement, rows: Map<string, HTMLElement>, hint: HTMLElement, reply: HTMLElement | null,
 *   changed: HTMLElement, status: HTMLElement, picked: string, pickers: {field: string, picker: ReturnType<typeof Picker.create>, value: any}[]}} Tell
 */

/** What is chosen under an answer and not saved yet, by field. The page is rebuilt in the other language, and this stays. @type {WeakMap<Turn, Map<string, any>>} */
const tellChosen = new WeakMap();

function buildChoices(tell, turn, field, t) {
  const chosen = tellChosen.get(turn);
  const choice = (value, text) => {
    const button = h('button', { type: 'button', className: 'chip', textContent: text });
    button.addEventListener('click', () => tellDetail(tell, turn, field, value, button));
    return button;
  };
  // Several can be chosen here, so nothing is saved before the button.
  const save = (value) => {
    const button = h('button', { type: 'button', className: 'tell-save solid', textContent: t.saveDetail });
    button.addEventListener('click', () => value().length && tellDetail(tell, turn, field, value()));
    return button;
  };
  if (Array.isArray(BLANK_PROFILE[field]) && profileChips(field).length) {
    const chips = profileChips(field).map((chip) => {
      const symbol = chip.querySelector('.interest-mark use')?.getAttribute('href')?.slice(3);
      return h('button', { type: 'button', className: 'chip', value: chip.value }, symbol ? icon(symbol) : null, h('span', { textContent: t[chipKey(chip)] }));
    });
    const pressed = () => chips.filter((chip) => chip.getAttribute('aria-pressed') === 'true').map((chip) => chip.value);
    for (const chip of chips) {
      chip.setAttribute('aria-pressed', String(Boolean(chosen.get(field)?.includes(chip.value))));
      chip.addEventListener('click', () => {
        chip.setAttribute('aria-pressed', String(chip.getAttribute('aria-pressed') !== 'true'));
        chosen.set(field, pressed());
      });
    }
    return h('div', { className: 'tell-row' }, h('div', { className: 'tell-many' }, ...chips), save(pressed));
  }
  if (profileChips(field).length) return h('div', { className: 'tell-chips' }, ...profileChips(field).map((chip) => choice(chip.value, t[chipKey(chip)])));
  if (field === 'entry_year') {
    const chips = PICKS.entry_year.options.slice(0, 14).map(({ value }) => value).map((year) => choice(year, String(year)));
    const older = chips.slice(7);
    for (const chip of older) chip.hidden = true;
    const more = h('button', { type: 'button', className: 'chip', textContent: t.earlierYears });
    more.addEventListener('click', () => {
      for (const chip of older) chip.hidden = false;
      more.hidden = true;
      older[0].focus({ preventScroll: true });
    });
    return h('div', { className: 'tell-chips' }, ...chips.slice(0, 7), more, ...older);
  }
  const { many } = PICKS[field];
  const held = { field, value: chosen.get(field) ?? (many ? [] : null), picker: null };
  // One value needs the button only when it was left in the box. A choice from the list is an answer by itself.
  const button = save(() => (typeof held.value === 'string' ? held.value.trim() : held.value ?? []));
  button.hidden = !many && held.value === null;
  held.picker = Picker.create({
    ...PICKS[field],
    inline: true,
    change: (value, how) => {
      held.value = value;
      chosen.set(field, value);
      button.hidden = !many && value === null;
      if (!many && how === 'picked' && value !== null) tellDetail(tell, turn, field, value);
    },
  });
  tell.pickers.push(held);
  return h('div', { className: 'tell-row' }, held.picker.root, button);
}

/** @returns {Tell | null} null for an answer that used no profile detail and lacks none. */
function buildTell(turn, t) {
  const { profile_used: used, profile_missing: missing = [], unknowns = [] } = turn.goal ?? {};
  // An answer that asks the student a question already says what it needs.
  const replies = turn.result.completion === 'clarify' ? [] : unknowns;
  if (!used && !missing.length && !replies.length) return null;
  const tell = { root: h('div', { className: 'answer-tell callout' }), rows: new Map(), picked: '', pickers: [] };
  if (!tellChosen.has(turn)) tellChosen.set(turn, new Map());
  for (const field of missing) {
    const row = h('div', { className: 'tell-row' }, h('p', {}, t.tellMore[field]), buildChoices(tell, turn, field, t));
    row.setAttribute('role', 'group');
    row.setAttribute('aria-label', t.tellMore[field]);
    tell.rows.set(field, row);
  }
  tell.hint = h('p', { className: 'tell-hint' }, t.tellMoreHint);
  tell.reply = replies.length ? h('div', { className: 'tell-row' }, h('p', {}, t.tellMoreReply), h('ul', {}, ...replies.map((text) => h('li', {}, text)))) : null;
  const again = h('button', { type: 'button', className: 'tell-again solid' }, icon('refresh'), h('span', {}, t.askWithProfile));
  again.addEventListener('click', () => send(true));
  tell.changed = h('div', { className: 'tell-changed' }, h('p', {}, t.profileChanged), again);
  tell.status = h('p', { className: 'tell-hint' });
  tell.status.setAttribute('role', 'status');
  tell.root.append(...[...tell.rows.values(), tell.hint, tell.status, tell.reply, tell.changed].filter(Boolean));
  return tell;
}

/** @param {Tell} tell */
function paintTell(tell, turn, t) {
  const { saved, status } = state.profile;
  const newest = turn === lastTurn();
  const open = (field) => newest && saved !== null && (tell.picked === field || lacks(saved, field));
  for (const [field, row] of tell.rows) row.hidden = !open(field);
  const asking = [...tell.rows.keys()].some(open);
  tell.hint.hidden = !asking;
  setText(tell.status, asking && status === 'saveFailed' ? t.profileSaveFailed : '');
  if (tell.reply) tell.reply.hidden = !newest;
  const used = Object.entries(turn.goal.profile_used ?? {});
  const changed = newest && saved !== null && !tell.picked
    && (used.some(([field, value]) => JSON.stringify(saved[field]) !== JSON.stringify(value)) || [...tell.rows.keys()].some((field) => given(saved[field])));
  tell.changed.hidden = !changed;
  tell.root.hidden = !asking && !changed && !(tell.reply && newest);
  const disabled = Boolean(tell.picked) || state.sending || state.opening || isBlocked();
  for (const control of tell.root.querySelectorAll('button, input')) control.disabled = disabled;
  for (const { field, picker, value } of tell.pickers) picker.paint({ value, lang: state.lang, t, label: t.tellMore[field], placeholder: t.pickHints[field], disabled });
}

/** Saves one detail to the profile. When it was the last one missing, asks the question again. */
async function tellDetail(tell, turn, field, value, button) {
  if (tell.picked || state.sending || turn !== lastTurn()) return;
  tell.picked = field;
  button?.setAttribute('aria-pressed', 'true');
  state.profile.draft[field] = value;
  saveProfile();
  render();
  await profileWrites;
  const { saved } = state.profile;
  if (given(saved[field])) {
    loadLabels();
    if (turn === lastTurn() && ![...tell.rows.keys()].some((other) => lacks(saved, other))) await send(true);
  }
  tell.picked = '';
  button?.removeAttribute('aria-pressed');
  render();
}

// ───────────────────────────────────────────── the profile

/** Maps each selectable avatar icon name to its SVG symbol in index.html. */
const AVATAR_SYMBOLS = {
  cap: 'site-enter', globe: 'site-oia', book: 'site-library', plane: 'plane',
  rocket: 'rocket', chip: 'chip', heart: 'heart',
};
let avatarOpen = false;

/** What each searchable field offers. The words come from profile-choices.js. */
const PICKS = (() => {
  const { majors, countries, languages, tests } = window.PROFILE_CHOICES;
  // South Korea sits in flags.webp right after the 198 international-student countries.
  const flagOf = new Map([...countries.map(([code], index) => [code, index]), ['KR', countries.length]]);
  const spoken = (list, group) => list.map(([ko, en, code, also]) => ({
    value: en, ko, en, also, group, flag: code ? flagOf.get(code) : null,
  }));
  const taught = spoken(languages.taught, ['부산외대 개설 언어', 'Taught at BUFS']);
  const other = spoken(languages.other, ['그 밖의 언어', 'Other languages']);
  const years = [];
  const thisYear = new Date().getFullYear();
  for (let year = thisYear + 1; year >= 1990; year--) years.push({ value: year, ko: String(year), en: String(year) });
  const gradTerms = [];
  for (let year = thisYear; year <= thisYear + 7; year++) {
    gradTerms.push(
      { value: `${year}-02`, ko: `${year}년 2월`, en: `Feb ${year}`, also: `${year} 2월 봄 spring february` },
      { value: `${year}-08`, ko: `${year}년 8월`, en: `Aug ${year}`, also: `${year} 8월 가을 fall august` },
    );
  }
  const majorOptions = majors.flatMap(({ college, majors: list }) => list.map(({ ko, en, division, was, also }) => ({
    value: ko, ko, en, group: college, detail: division,
    // Many students still call a 전공 by the 학과 it was.
    also: [ko.replace(/학?전공$/, '학과'), was, also].filter(Boolean).join(' '),
  })));
  const countryOptions = countries.map(([, ko, en, also], flag) => ({ value: en, ko, en, also, flag }));
  const targetCountryOptions = [
    ...countryOptions,
    { value: 'South Korea', ko: '대한민국', en: 'South Korea', also: '한국 Korea KR', flag: countries.length },
  ];
  const visaOptions = [
    { value: 'D-2', ko: 'D-2', en: 'D-2', detail: ['유학 · 교환', 'Study / Exchange'], also: '유학 교환학생 학위' },
    { value: 'D-4', ko: 'D-4', en: 'D-4', detail: ['어학연수', 'Language training'], also: '어학당 한국어연수' },
    { value: 'D-10', ko: 'D-10', en: 'D-10', detail: ['구직', 'Job seeking'], also: '취업준비 구직' },
    { value: 'F', ko: 'F계열', en: 'F-series', detail: ['F-2 · F-4 · F-5 · F-6', 'F-2 · F-4 · F-5 · F-6'], also: 'F-2 F-4 F-5 F-6 거주 재외동포 영주 결혼' },
    { value: 'other', ko: '기타', en: 'Other', detail: ['그 밖의 체류 자격', 'Other visa'], also: '기타 비자' },
  ];
  const testOptions = tests.flatMap(({ group, items }) => items.map(([value, ko, en, code, also]) => ({
    value, ko, en, also, group, flag: code ? flagOf.get(code) : null,
  })));
  return {
    // A major is saved by its Korean name, the one BUFS uses on its pages.
    department: { own: true, options: majorOptions },
    second_major: { own: true, options: majorOptions },
    entry_year: { numeric: true, options: years },
    expected_graduation: { options: gradTerms },
    nationality: { sorted: true, options: countryOptions },
    target_countries: { sorted: true, many: 5, options: targetCountryOptions },
    visa_type: { options: visaOptions },
    languages_spoken: { many: 8, options: [...taught, ...other].map((option) => ({ ...option, group: undefined })) },
    languages_to_learn: { many: 8, options: [...taught, ...other] },
    language_tests: { many: 6, own: true, options: testOptions },
  };
})();
/** @type {Map<string, ReturnType<typeof Picker.create>>} the profile window's own pickers, by field */
const pickers = new Map();

/**
 * As the server will store it: text trimmed with single spaces, blank as null, keys in one order so two can be compared.
 * Conditional details (nationality/visa for international, commute_mode for commuting) stay in the draft if toggled off, unsent.
 */
function normalProfile(profile) {
  const tidy = (text) => text?.replace(/\s+/g, ' ').trim() || null;
  const international = profile.student_group === 'international';
  const nationality = international ? tidy(profile.nationality) : null;
  const visa_type = international ? profile.visa_type || null : null;
  const commute_mode = profile.housing === 'commuting' ? profile.commute_mode || null : null;
  return {
    ...BLANK_PROFILE, ...profile,
    name: tidy(profile.name), department: tidy(profile.department), second_major: tidy(profile.second_major),
    nationality, visa_type, commute_mode, note: tidy(profile.note),
  };
}
const profileKey = (profile) => JSON.stringify(normalProfile(profile));
const factsKey = (profile) => profileKey({ ...profile, name: null, avatar_color: null, avatar_icon: null });

function unsavedProfile() {
  const { saved, draft, queued, status } = state.profile;
  return queued > 0 || status === 'saveFailed' || (saved !== null && profileKey(draft) !== profileKey(saved));
}

async function loadProfile() {
  if (signedOut() || unsavedProfile()) return;
  const profile = state.profile;
  const before = profile.saved;
  let saved = null;
  try {
    const response = await fetch('/api/profile', { cache: 'no-store' });
    // A server that still runs older code does not know the newer fields.
    if (response.ok) saved = { ...BLANK_PROFILE, ...await response.json() };
  } catch {
    // Offline reads the same as a refusal.
  }
  // Something typed or written while this was on its way is newer than the answer.
  if (unsavedProfile() || profile.saved !== before) return;
  if (saved) Object.assign(profile, { saved, draft: { ...saved }, status: '' });
  else profile.status = 'loadFailed';
  render();
}

function retryProfile() {
  state.profile.status = '';
  render();
  loadProfile();
}

let profileWrites = Promise.resolve();

/** The fields to send: what the student changed here, and what a failed write may or may not have stored. */
function profileChanges() {
  const { saved, draft, resend } = state.profile;
  const [next, kept] = [normalProfile(draft), normalProfile(saved)];
  const changes = Object.fromEntries(Object.entries(next).filter(([field, value]) => resend.has(field) || JSON.stringify(value) !== JSON.stringify(kept[field])));
  if (changes.nationality || changes.visa_type) changes.student_group = next.student_group; // refused without student_group
  if (changes.commute_mode) changes.housing = next.housing; // refused without commuting
  return changes;
}

/**
 * Sends only what changed, so a tab that has been open for long cannot put old details back over newer ones. Writes go one
 * after another, so an older one cannot land last. After a failure the next call sends again.
 */
function saveProfile() {
  const profile = state.profile;
  // Until a load has succeeded, the blank fields must not replace what is stored.
  if (!profile.saved || !Object.keys(profileChanges()).length) return;
  profile.queued++;
  profileWrites = profileWrites.then(async () => {
    const changes = profileChanges();
    if (Object.keys(changes).length) {
      try {
        const response = await fetch('/api/profile', { method: 'PATCH', headers: { 'content-type': 'application/json' }, body: JSON.stringify(changes), keepalive: true });
        if (!response.ok) throw new Error(response.statusText);
        takeSaved(await response.json(), changes);
      } catch {
        profile.resend = new Set([...profile.resend, ...Object.keys(changes)]);
        profile.status = 'saveFailed';
      }
    }
    profile.queued--;
    render();
  });
}

/** The answer holds the whole profile, so it also brings what another tab stored. What the student has typed since stays. */
function takeSaved(saved, sent) {
  const profile = state.profile;
  const [before, draft] = [normalProfile(profile.saved), normalProfile(profile.draft)];
  for (const field of Object.keys(BLANK_PROFILE)) {
    const mine = JSON.stringify(draft[field]);
    const untouched = mine === JSON.stringify((field in sent ? sent : before)[field]);
    if (untouched && mine !== JSON.stringify(saved[field])) profile.draft[field] = saved[field];
  }
  Object.assign(profile, { saved, resend: new Set(), status: 'saved' });
  if (factsKey(saved) !== factsKey(before)) {
    // The marks were for the old details. The window asks for new ones when it closes, not after every field.
    labelsAsked++;
    state.labels = new Map();
  }
}

function clearProfile() {
  disarmDelete();
  state.profile.draft = { ...BLANK_PROFILE };
  state.profile.resend = new Set(Object.keys(BLANK_PROFILE)); // also what another tab may have added
  // The button is about to hide, and focus should stay in the window.
  $('#profile-title').focus({ preventScroll: true });
  saveProfile();
  render();
}

function paintAvatarBadge(badge, profile) {
  const name = profile?.name;
  const color = profile?.avatar_color;
  const symbol = AVATAR_SYMBOLS[profile?.avatar_icon];
  const shown = Boolean(name || color || symbol);
  badge.hidden = !shown;
  badge.previousElementSibling.toggleAttribute('hidden', shown);
  if (color) badge.dataset.color = color;
  else delete badge.dataset.color;
  if (!shown) {
    badge.replaceChildren();
    delete badge.dataset.kind;
    return;
  }
  const kind = symbol ? `icon:${symbol}` : name ? 'text' : 'icon:person';
  if (kind === 'text') {
    if (badge.dataset.kind !== 'text') badge.replaceChildren();
    badge.dataset.kind = 'text';
    setText(badge, Array.from(name)[0].toUpperCase());
  } else if (badge.dataset.kind !== kind) {
    badge.dataset.kind = kind;
    badge.replaceChildren(icon(kind.slice(5)));
  }
}

function paintProfile(t) {
  const { saved, draft, status } = state.profile;
  const name = saved?.name;
  setText($('.hero .intro'), (name ? t.greeting(name) : '') + t.intros[state.intro]);
  for (const badge of document.querySelectorAll('.bar-face .profile-badge, .menu-face .profile-badge')) paintAvatarBadge(badge, saved);
  paintAvatarBadge($('.profile-face .profile-badge'), draft);
  const flagIndex = (profile) => (profile?.student_group === 'international'
    ? PICKS.nationality.options.find((option) => [option.value, option.ko, option.en].includes(profile.nationality))?.flag
    : undefined);
  const paintFlag = (node, index) => {
    node.hidden = index === undefined;
    if (index === undefined) return;
    node.style.setProperty('--column', index % 14);
    node.style.setProperty('--row', Math.floor(index / 14));
  };
  paintFlag($('.profile-face .profile-flag'), flagIndex(draft));
  const savedFlag = flagIndex(saved);
  for (const node of document.querySelectorAll('.menu-face .profile-flag, .bar-face .profile-flag')) paintFlag(node, savedFlag);
  setText($('#menu-name'), signedOut() ? t.signIn : name || t.profile);
  $('#menu-profile').setAttribute('aria-label', signedOut() ? t.signIn : name ? `${t.profile}, ${name}` : t.profile);

  const avatarColor = draft.avatar_color ?? 'gold';
  const avatarIcon = draft.avatar_icon ?? '';
  $('#profile-avatar-panel').inert = !avatarOpen;
  for (const toggle of [$('#avatar-face-toggle'), $('#avatar-toggle')]) toggle.setAttribute('aria-expanded', String(avatarOpen));
  setText($('#avatar-toggle span'), avatarOpen ? t.avatarDone : t.avatarCustomize);
  for (const swatch of document.querySelectorAll('[data-avatar-color]')) {
    swatch.setAttribute('aria-pressed', String(swatch.dataset.avatarColor === avatarColor));
  }
  for (const button of document.querySelectorAll('[data-avatar-icon]')) {
    button.setAttribute('aria-pressed', String(button.dataset.avatarIcon === avatarIcon));
  }

  $('#profile-fields').disabled = !saved;
  for (const field of document.querySelectorAll('[data-profile]')) {
    const value = String(draft[field.dataset.profile] ?? '');
    if (field.value !== value) field.value = value;
  }
  const noteText = draft.note ?? '';
  $('#profile-note').placeholder = t.profileNoteExample;
  const noteCount = $('#profile-note-count');
  setText(noteCount, `${noteText.length} / 200`);
  noteCount.toggleAttribute('data-near', noteText.length >= 170);
  for (const button of document.querySelectorAll('[data-note-chip]')) {
    const phrase = t.noteQuick[Number(button.dataset.noteChip)];
    setText(button, phrase);
    button.setAttribute('aria-pressed', String(Boolean(phrase && noteText.includes(phrase))));
  }
  $('#profile-nationality').inert = draft.student_group !== 'international';
  $('#profile-commute').inert = draft.housing !== 'commuting';
  const showTargets = draft.interests.some((item) => item === 'study_abroad' || item === 'careers_abroad') || draft.target_countries.length > 0;
  $('#profile-targets').inert = !showTargets;

  // Compact live summary bar: reflects the core academic & campus details filled so far.
  const norm = normalProfile(draft);
  const summaryParts = [
    norm.department && detailWord('department', norm.department, t),
    norm.year_of_study && detailWord('year_of_study', norm.year_of_study, t),
    norm.entry_year && detailWord('entry_year', norm.entry_year, t),
    norm.enrollment_status && detailWord('enrollment_status', norm.enrollment_status, t),
    norm.visa_type && detailWord('visa_type', norm.visa_type, t),
    norm.housing && detailWord('housing', norm.housing, t),
  ].filter(Boolean);
  const buckets = [
    Boolean(norm.department),
    Boolean(norm.entry_year || norm.expected_graduation),
    Boolean(norm.year_of_study),
    Boolean(norm.enrollment_status || norm.academic_track.length),
    Boolean(norm.student_group),
    Boolean(norm.housing),
    norm.interests.length > 0 || norm.current_focus.length > 0,
    norm.languages_spoken.length > 0 || norm.languages_to_learn.length > 0,
    norm.language_tests.length > 0 || Boolean(norm.second_major) || norm.target_countries.length > 0,
    Boolean(norm.note),
  ];
  const filled = buckets.filter(Boolean).length;
  const summary = $('#profile-summary');
  summary.toggleAttribute('data-empty', filled === 0);
  setText($('#profile-summary-text'), summaryParts.join(' · ') || (filled ? t.profile : t.profileSummaryEmpty));
  setText($('#profile-summary-count'), t.profileSummaryFilled(filled, buckets.length));
  $('#profile-meter-fill').style.setProperty('--fill', String(filled / buckets.length));
  for (const [field, picker] of pickers) {
    const label = t[document.querySelector(`#profile [data-pick="${field}"] label`).dataset.t];
    picker.paint({ value: draft[field], lang: state.lang, t, label, placeholder: t.pickHints[field], disabled: !saved });
  }
  for (const chip of document.querySelectorAll('#profile [data-chip]')) {
    const held = draft[chip.dataset.chip];
    chip.setAttribute('aria-pressed', String(Array.isArray(held) ? held.includes(chip.value) : held === chip.value));
  }
  const pickedInterests = draft.interests.length;
  const count = $('#profile-interests-count');
  count.hidden = !pickedInterests;
  setText(count, pickedInterests ? t.interestsChosen(pickedInterests) : '');
  document.querySelectorAll('.profile-chips').forEach(slidePick);
  const notes = { saved: t.profileSaved, saveFailed: t.profileSaveFailed, loadFailed: t.profileLoadFailed };
  setText($('#profile-status'), notes[status] ?? '');
  // The form waits for what is saved. Why it does, and the way out, stand over it and not only at its end.
  const lost = $('#profile-lost');
  lost.hidden = status !== 'loadFailed';
  if (!lost.hidden) fill(lost, h('span', {}, t.profileLoadFailed), retryButton(retryProfile, 'small'));
  $('#clear-profile').hidden = !saved || [draft, saved].every((profile) => profileKey(profile) === profileKey(BLANK_PROFILE));
}

/** Puts the dark pick of a row of choices under the chosen one. */
function slidePick(group) {
  const pick = group.querySelector('.chip-pick');
  const chip = group.querySelector('[aria-pressed="true"]');
  pick.toggleAttribute('data-on', Boolean(chip));
  if (!chip?.offsetWidth) return;
  pick.style.setProperty('--left', `${chip.offsetLeft}px`);
  pick.style.setProperty('--top', `${chip.offsetTop}px`);
  pick.style.setProperty('--width', `${chip.offsetWidth}px`);
  pick.style.setProperty('--height', `${chip.offsetHeight}px`);
}

function openProfile() {
  if (signedOut()) return askToSignIn();
  $('#profile').showModal();
  loadProfile();
}

function wireProfile() {
  const panel = $('#profile');
  const changed = () => {
    if (state.profile.status === 'saved') state.profile.status = '';
  };
  for (const host of panel.querySelectorAll('[data-pick]')) {
    const field = host.dataset.pick;
    const picker = Picker.create({
      ...PICKS[field],
      change: (value, how) => {
        state.profile.draft[field] = value;
        changed();
        if (how !== 'typing') saveProfile();
        render();
      },
    });
    host.append(picker.root);
    host.querySelector('label').htmlFor = picker.input.id;
    pickers.set(field, picker);
  }
  // Tells the pick where to be when the window opens or turns, without a glide.
  const watch = new ResizeObserver((entries) => entries.forEach(({ target }) => {
    delete target.dataset.live;
    slidePick(target);
  }));
  panel.querySelectorAll('.profile-chips').forEach((group) => watch.observe(group));
  panel.addEventListener('input', (event) => {
    const field = event.target.dataset.profile;
    if (!field) return;
    state.profile.draft[field] = event.target.value || null;
    changed();
    render();
  });
  panel.addEventListener('change', saveProfile);
  panel.addEventListener('click', (event) => {
    if (event.target.closest('#avatar-face-toggle, #avatar-toggle')) {
      avatarOpen = !avatarOpen;
      render();
      return;
    }
    const swatch = event.target.closest('[data-avatar-color]');
    if (swatch) {
      const picked = swatch.dataset.avatarColor;
      state.profile.draft.avatar_color = picked === 'gold' ? null : picked;
      saveProfile();
      render();
      return;
    }
    const iconButton = event.target.closest('[data-avatar-icon]');
    if (iconButton) {
      const picked = iconButton.dataset.avatarIcon || null;
      state.profile.draft.avatar_icon = state.profile.draft.avatar_icon === picked ? null : picked;
      saveProfile();
      render();
      return;
    }
    const noteChip = event.target.closest('[data-note-chip]');
    if (noteChip) {
      const phrase = words().noteQuick[Number(noteChip.dataset.noteChip)];
      const current = (state.profile.draft.note ?? '').trim();
      if (phrase && !current.includes(phrase)) {
        const next = current ? `${current}, ${phrase}` : phrase;
        if (next.length <= 200) {
          state.profile.draft.note = next;
          changed();
          saveProfile();
          render();
        }
      }
      $('#profile-note').focus({ preventScroll: true });
      return;
    }
    const chip = event.target.closest('[data-chip]');
    if (!chip) return;
    const { draft } = state.profile;
    const { chip: field } = chip.dataset;
    const held = draft[field];
    if (Array.isArray(held)) draft[field] = held.includes(chip.value) ? held.filter((value) => value !== chip.value) : [...held, chip.value];
    else draft[field] = held === chip.value ? null : chip.value;
    if (!Array.isArray(held)) chip.parentElement.dataset.live = '';
    saveProfile();
    render();
  });
  // At the foot of the side menu on a wide screen, in the top bar on a narrow one, which has no side menu.
  for (const opener of [$('#menu-profile'), $('#profile-toggle')]) opener.addEventListener('click', openProfile);
  $('#profile-close').addEventListener('click', () => panel.close());
  // A press on the dimmed page closes it. One that began inside, such as selecting text, does not.
  let pressedOutside = false;
  panel.addEventListener('pointerdown', (event) => { pressedOutside = event.target === panel; });
  panel.addEventListener('click', (event) => event.target === panel && pressedOutside && panel.close());
  panel.addEventListener('close', () => {
    avatarOpen = false;
    disarmDelete();
    saveProfile();
    profileWrites.then(loadLabels);
  });
  // Text still in a field when the tab closes has had no change event yet.
  addEventListener('pagehide', saveProfile);
}
