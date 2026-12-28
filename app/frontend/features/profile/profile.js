'use strict';

// ───────────────────────────────────────────── what an answer was based on

/** The profile window's own chips for a field, so its choices and their words are listed once. */
const profileChips = (field) => [...document.querySelectorAll(`#profile [data-chip="${field}"]`)];

function detailWord(field, value, t) {
  if (Array.isArray(value)) return value.map((one) => detailWord(field, one, t)).join(', ');
  if (field === 'entry_year') return t.enteredIn(value);
  if (field === 'note') return t.profileNoteUsed;
  const chip = profileChips(field).find((choice) => choice.value === value);
  if (chip) return t[chip.dataset.t];
  return PICKS[field]?.options.find((option) => [option.value, option.ko, option.en].includes(value))?.[state.lang] ?? String(value);
}

/** The line under an answer that names the profile details it used. It opens the profile, where a wrong one can be put right. */
function buildBasis(turn, t) {
  const used = Object.entries(turn.goal?.profile_used ?? {});
  if (!used.length) return null;
  const text = t.basedOn(used.map(([field, value]) => detailWord(field, value, t)).join(' · '));
  const line = h('button', { type: 'button', className: 'answer-basis' }, icon('person'), h('span', {}, text));
  line.setAttribute('aria-haspopup', 'dialog');
  line.setAttribute('aria-label', `${text}. ${t.openProfile}`);
  line.addEventListener('click', openProfile);
  return line;
}

const given = (value) => value !== null && value.length !== 0;
const lacks = (profile, field) => !given(profile[field]) && (field !== 'nationality' || profile.student_group === 'international');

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
    const button = h('button', { type: 'button', textContent: text });
    button.addEventListener('click', () => tellDetail(tell, turn, field, value, button));
    return button;
  };
  // Several can be chosen here, so nothing is saved before the button.
  const save = (value) => {
    const button = h('button', { type: 'button', className: 'tell-save', textContent: t.saveDetail });
    button.addEventListener('click', () => value().length && tellDetail(tell, turn, field, value()));
    return button;
  };
  if (field === 'interests') {
    const chips = profileChips(field).map((chip) => h('button', { type: 'button', value: chip.value, textContent: t[chip.dataset.t] }));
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
  if (profileChips(field).length) return h('div', { className: 'tell-chips' }, ...profileChips(field).map((chip) => choice(chip.value, t[chip.dataset.t])));
  if (field === 'entry_year') {
    const chips = PICKS.entry_year.options.slice(0, 14).map(({ value }) => value).map((year) => choice(year, String(year)));
    const older = chips.slice(7);
    for (const chip of older) chip.hidden = true;
    const more = h('button', { type: 'button', textContent: t.earlierYears });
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
  const tell = { root: h('div', { className: 'answer-tell' }), rows: new Map(), picked: '', pickers: [] };
  if (!tellChosen.has(turn)) tellChosen.set(turn, new Map());
  for (const field of missing) {
    const row = h('div', { className: 'tell-row' }, h('p', {}, t.tellMore[field]), buildChoices(tell, turn, field, t));
    row.setAttribute('role', 'group');
    row.setAttribute('aria-label', t.tellMore[field]);
    tell.rows.set(field, row);
  }
  tell.hint = h('p', { className: 'tell-hint' }, t.tellMoreHint);
  tell.reply = replies.length ? h('div', { className: 'tell-row' }, h('p', {}, t.tellMoreReply), h('ul', {}, ...replies.map((text) => h('li', {}, text)))) : null;
  const again = h('button', { type: 'button', className: 'tell-again' }, icon('refresh'), h('span', {}, t.askWithProfile));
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
  const disabled = Boolean(tell.picked) || state.sending || state.opening;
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

/** What each searchable field offers. The words come from profile-choices.js. */
const PICKS = (() => {
  const { majors, countries, languages } = window.PROFILE_CHOICES;
  const spoken = (list, group) => list.map(([ko, en, also]) => ({ value: en, ko, en, also, group }));
  const taught = spoken(languages.taught, ['부산외대 개설 언어', 'Taught at BUFS']);
  const other = spoken(languages.other, ['그 밖의 언어', 'Other languages']);
  const years = [];
  for (let year = new Date().getFullYear() + 1; year >= 1990; year--) years.push({ value: year, ko: String(year), en: String(year) });
  return {
    // A major is saved by its Korean name, the one BUFS uses on its pages.
    department: { own: true, options: majors.flatMap(({ college, majors: list }) => list.map(({ ko, en, division, was, also }) => ({
      value: ko, ko, en, group: college, detail: division,
      // Many students still call a 전공 by the 학과 it was.
      also: [ko.replace(/학?전공$/, '학과'), was, also].filter(Boolean).join(' '),
    }))) },
    entry_year: { numeric: true, options: years },
    nationality: { sorted: true, options: countries.map(([, ko, en, also], flag) => ({ value: en, ko, en, also, flag })) },
    languages_spoken: { many: 8, options: [...taught, ...other].map((option) => ({ ...option, group: undefined })) },
    languages_to_learn: { many: 8, options: [...taught, ...other] },
  };
})();
/** @type {Map<string, ReturnType<typeof Picker.create>>} the profile window's own pickers, by field */
const pickers = new Map();

/**
 * As the server will store it: text trimmed with single spaces, blank as null, keys in one order so two can be compared.
 * Only an international student has a nationality. One typed before switching to domestic stays in the field, unsent.
 */
function normalProfile(profile) {
  const tidy = (text) => text?.replace(/\s+/g, ' ').trim() || null;
  const nationality = profile.student_group === 'international' ? tidy(profile.nationality) : null;
  return { ...BLANK_PROFILE, ...profile, name: tidy(profile.name), department: tidy(profile.department), nationality, note: tidy(profile.note) };
}
const profileKey = (profile) => JSON.stringify(normalProfile(profile));
const factsKey = (profile) => profileKey({ ...profile, name: null });

function unsavedProfile() {
  const { saved, draft, queued, status } = state.profile;
  return queued > 0 || status === 'saveFailed' || (saved !== null && profileKey(draft) !== profileKey(saved));
}

async function loadProfile() {
  if (unsavedProfile()) return;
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

let profileWrites = Promise.resolve();

/** The fields to send: what the student changed here, and what a failed write may or may not have stored. */
function profileChanges() {
  const { saved, draft, resend } = state.profile;
  const [next, kept] = [normalProfile(draft), normalProfile(saved)];
  const changes = Object.fromEntries(Object.entries(next).filter(([field, value]) => resend.has(field) || JSON.stringify(value) !== JSON.stringify(kept[field])));
  if (changes.nationality) changes.student_group = next.student_group; // one is refused without the other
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

function paintProfile(t) {
  const { saved, draft, status } = state.profile;
  const name = saved?.name;
  setText($('.hero .intro'), (name ? t.greeting(name) : '') + t.intro);
  for (const badge of document.querySelectorAll('.profile-badge')) {
    setText(badge, name ? Array.from(name)[0].toUpperCase() : '');
    badge.hidden = !name;
    badge.previousElementSibling.toggleAttribute('hidden', Boolean(name));
  }
  setText($('#menu-name'), name || t.profile);
  $('#menu-profile').setAttribute('aria-label', name ? `${t.profile}, ${name}` : t.profile);

  $('#profile-fields').disabled = !saved;
  for (const field of document.querySelectorAll('[data-profile]')) {
    const value = String(draft[field.dataset.profile] ?? '');
    if (field.value !== value) field.value = value;
  }
  $('#profile-note').placeholder = t.profileNoteExample;
  $('#profile-nationality').inert = draft.student_group !== 'international';
  for (const [field, picker] of pickers) {
    const label = t[document.querySelector(`#profile [data-pick="${field}"] label`).dataset.t];
    picker.paint({ value: draft[field], lang: state.lang, t, label, placeholder: t.pickHints[field], disabled: !saved });
  }
  for (const chip of document.querySelectorAll('#profile [data-chip]')) {
    const held = draft[chip.dataset.chip];
    chip.setAttribute('aria-pressed', String(Array.isArray(held) ? held.includes(chip.value) : held === chip.value));
  }
  document.querySelectorAll('.profile-chips').forEach(slidePick);
  const notes = { saved: t.profileSaved, saveFailed: t.profileSaveFailed, loadFailed: t.profileLoadFailed };
  setText($('#profile-status'), notes[status] ?? '');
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
    disarmDelete();
    saveProfile();
    profileWrites.then(loadLabels);
  });
  // Text still in a field when the tab closes has had no change event yet.
  addEventListener('pagehide', saveProfile);
}
