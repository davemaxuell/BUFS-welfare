'use strict';

/**
 * What a finished turn ended in. `ok` is the page's reading of the server's status and success flag.
 * @typedef {{kind: 'done', ok?: boolean, status: string, completion?: 'complete' | 'partial' | 'clarify', answer: string, seconds?: number}
 *  | {kind: 'error', message: string, seconds: number}
 *  | {kind: 'stopped' | 'superseded' | 'interrupted', seconds: number}} Result
 * A null result means this message is queued or running. Every result also carries `raw`, the terminal stream line as received.
 * @typedef {{objective: string, checks: string[], constraints: string[], unknowns: string[], plan: string[], optional_context?: string[],
 *   profile_used?: Record<string, string | number>, profile_missing?: string[]}} Goal `profile_used` holds the details as they were when the question was asked.
 * @typedef {{steps: number, max_steps: number, tokens: {input: number, output: number}, cost_usd: number, in_flight: number,
 *   usage_incomplete: boolean, limits: {max_seconds?: number, max_tokens?: number, max_usd?: number}}} Usage
 * @typedef {{task: string, goal: Goal | null, steps: string[], startedAt: number, createdAt: number | null, stepsOpen: boolean, traceOpen: boolean,
 *   usage: Usage | null, queuePosition?: number, stopping?: boolean,
 *   messageId: string, runId: string | null, status: string, result: Result | null, retry: boolean,
 *   notices: {url: string, title: {ko: string, en: string}, board: {ko: string, en: string}}[]}} Turn `runId` is null until the server has the question.
 * @typedef {'student' | 'developer'} Mode Who the page is drawn for. Student is the product; developer adds the process behind each answer.
 */

/**
 * @typedef {{name: string | null, avatar_color: string | null, avatar_icon: string | null, department: string | null, second_major: string | null,
 *   entry_year: number | null, expected_graduation: string | null, year_of_study: string | null, enrollment_status: string | null,
 *   academic_track: string[], student_group: string | null, nationality: string | null, visa_type: string | null,
 *   housing: string | null, commute_mode: string | null, current_focus: string[], interests: string[], target_countries: string[],
 *   languages_spoken: string[], languages_to_learn: string[], language_tests: string[], note: string | null}} Profile
 */
const app = $('#app');
/** A server that others can reach has developer mode only with a login for it (DeveloperMode). */
const canDevelop = !('hosted' in root.dataset) || 'developer' in root.dataset;
/** Where there is a login, the server knows whether the mode is on. Elsewhere this browser remembers it. */
function firstMode() {
  if (root.dataset.developer) return root.dataset.developer === 'on' ? 'developer' : 'student';
  return (canDevelop && store.read('mode', ['student', 'developer'])) || 'student';
}

/** @type {Profile} */
const BLANK_PROFILE = {
  name: null, avatar_color: null, avatar_icon: null, department: null, second_major: null, entry_year: null,
  expected_graduation: null, year_of_study: null, enrollment_status: null, academic_track: [], student_group: null,
  nationality: null, visa_type: null, housing: null, commute_mode: null, current_focus: [], interests: [],
  target_countries: [], languages_spoken: [], languages_to_learn: [], language_tests: [], note: null,
};

/** The page's whole state. Everything on screen is drawn from it by `render`. */
const state = {
  lang: store.read('lang', ['ko', 'en']) ?? (navigator.language.startsWith('ko') ? 'ko' : 'en'),
  theme: root.dataset.theme,
  /** @type {Mode} */
  mode: firstMode(),
  draft: '',
  hintOpen: false,
  /** Whether the next question is searched thoroughly. The student's choice lasts on this device until they change it. */
  thorough: store.read('thorough', ['on']) === 'on',
  /** Whether the brief note about thorough search is currently popped up after switching it on. */
  thoroughHint: false,
  conversationId: null,
  opening: location.pathname.startsWith('/t/'),
  sending: false,
  issue: '',
  /**
   * Until when the server takes no new question after three refusals, in seconds. The page brings it along, and so do every chat that
   * is opened, the third refusal and a question that the server did not take. The answers in a chat do not count, because only the
   * server knows if a block still holds.
   */
  blockedUntil: Number(root.dataset.blockedUntil ?? 0),
  /** @type {(keyof typeof EXAMPLES)[]} */
  examples: pickExamples(),
  hero: pickHero(),
  intro: pickIntro(),
  /** @type {{status: 'loading' | 'ready' | 'error', checking: boolean, items: NoticeItem[]}} */
  notices: { status: 'loading', checking: false, items: [] },
  /** Copies of the notices the next question carries, in the order they were attached, so they outlive a refresh of the panel. @type {NoticeItem[]} */
  attached: [],
  /** The attached notices the server last said are gone from the BUFS site, marked on their cards until taken off. @type {string[]} */
  goneNotices: [],
  /** The notices the student bookmarked, newest first. Copies, so they outlive the day's lineup; they live on this device only. @type {SavedNotice[]} */
  saved: readSaved(),
  /** Which list the notices panel shows. It lasts the browser tab's session. @type {'top' | 'saved'} */
  noticeTab: readNoticeTab(),
  noticeFilter: readNoticeFilter(),
  /** The keys of the notices whose deadlines the server still rechecks; null until it has answered. @type {Set<string> | null} */
  followed: null,
  /** Today's notices the student had not seen before this visit. It only grows while the page is open, so the dots stay until the next visit. @type {Set<string>} */
  unseen: new Set(),
  labels: new Map(), // by notice key: 'group' for one meant for this student, 'interest' for one close to what they want
  /** @type {Turn[]} */
  turns: [],
  /**
   * `saved` is the server's copy, null until one has loaded. `draft` is what the fields show.
   * `queued` counts the writes still on their way. `resend` holds the fields to send again even if they look unchanged.
   * @type {{saved: Profile | null, draft: Profile, queued: number, resend: Set<string>, status: '' | 'saved' | 'saveFailed' | 'loadFailed'}}
   */
  profile: { saved: null, draft: { ...BLANK_PROFILE }, queued: 0, resend: new Set(), status: '' },
};

/** The words for the current language and audience. */
const words = () => VOICES[state.lang][state.mode];
const lastTurn = () => state.turns.at(-1);
const isRunning = () => lastTurn()?.result === null;
const isBlocked = () => Date.now() < state.blockedUntil * 1000;
/** 'home' before the first question, 'working' while the last turn runs, 'answer' once it has ended. */
const viewOf = () => state.opening ? 'opening' : !state.turns.length ? 'home' : isRunning() ? 'working' : 'answer';
