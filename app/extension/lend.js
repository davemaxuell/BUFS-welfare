'use strict';

/**
 * Lends the server one window of this Chrome, for one visit to the student portal.
 *
 * Gemini moves through the pages of the portal and fills in forms with the student, so the reader on the server needs the page itself.
 * It speaks the protocol of Chrome's own developer tools, as Playwright does. COMMANDS says what of it may reach the window.
 *
 * - Only the window that this file opens is lent, and only while it shows the portal. The student signs in there before that. So
 *   nobody sees the password, and the cookies stay here.
 * - While the server reads, the window loads only the portal, and nothing leaves it that could change something. Only a lookup may
 *   send its own page back.
 * - The student gets the page to themselves for that. Then everything works as in any other window.
 *
 * The way of answering follows Playwright's extension (Apache 2.0), packages/extension/src/clientSession.ts.
 */
const PORTAL = 'https://m.bufs.ac.kr';
/** Draws the document that a lookup has made. */
const PRINTER = 'https://rdserver.bufs.ac.kr:8443/ReportingServer/service';

const onPortal = url => URL.canParse(url) && new URL(url).origin === PORTAL;
const isBlank = url => !url || url.startsWith('about:') || url.startsWith('chrome-error:');

const any = () => true;
/** What the reader may ask of a page, and which words it may use. None of it reads a cookie, a file or another window. */
const COMMANDS = {
  'DOM.describeNode': any,
  'DOM.getBoxModel': any,
  'DOM.getContentQuads': any,
  'DOM.getFrameOwner': any,
  'DOM.resolveNode': any,
  'DOM.scrollIntoViewIfNeeded': any,
  'Emulation.setDeviceMetricsOverride': any,
  'Emulation.setEmulatedMedia': any,
  'Emulation.setFocusEmulationEnabled': any,
  // As it is, or not at all. Nobody can turn a request into another one.
  'Fetch.continueRequest': words => Object.keys(words).every(word => word === 'requestId'),
  'Fetch.failRequest': any,
  'Input.dispatchKeyEvent': any,
  'Input.dispatchMouseEvent': any,
  'Input.insertText': any,
  'Log.enable': any,
  'Network.enable': any,
  'Network.setCacheDisabled': any,
  'Page.addScriptToEvaluateOnNewDocument': any,
  'Page.bringToFront': any,
  'Page.createIsolatedWorld': any,
  'Page.enable': any,
  'Page.getFrameTree': any,
  'Page.handleJavaScriptDialog': any,
  'Page.navigate': ({ url }) => url === 'about:blank' || onPortal(url),
  'Page.reload': any,
  'Page.removeScriptToEvaluateOnNewDocument': any,
  'Page.setInterceptFileChooserDialog': any,
  'Page.setLifecycleEventsEnabled': any,
  'Page.stopLoading': any,
  'Runtime.addBinding': any,
  'Runtime.callFunctionOn': any,
  'Runtime.enable': any,
  'Runtime.evaluate': any,
  'Runtime.getProperties': any,
  'Runtime.releaseObject': any,
  'Runtime.runIfWaitingForDebugger': any,
};
/** What Playwright asks of a whole browser. Chrome never hears of it. */
const OF_THE_BROWSER = {
  'Browser.getVersion': { protocolVersion: '1.3', product: 'Chrome/Lent', userAgent: 'Lent' },
  'Browser.setDownloadBehavior': {},
  'Target.attachToBrowserTarget': { sessionId: 'visit' },
  'Target.detachFromTarget': {},
  'Target.getTargetInfo': {},
};
/** The parts of a message that carry a sign-in. */
const SECRET = /^(?:cookie|set-cookie|authorization|proxy-authorization)$/i;
const KINDS = ['main_frame', 'sub_frame', 'stylesheet', 'script', 'image', 'font', 'object', 'xmlhttprequest', 'ping', 'csp_report',
  'media', 'websocket', 'webtransport', 'webbundle', 'other'];

/** Runs in the pages of the portal before the window is lent. `press` leads to the sign-in page, as a visitor would go there. */
function lookForSignIn(press) {
  const says = (el, ...names) => [el.value, el.textContent, el.title, el.ariaLabel, el.alt, el.querySelector('img')?.alt]
    .some(words => names.includes(words?.replace(/\s/g, '').toLowerCase()));
  const shown = [...document.querySelectorAll('a,button,[role=button],input[type=button],input[type=submit],input[type=image]')]
    .filter(el => el.checkVisibility({ checkVisibilityCSS: true }) && !el.disabled);
  if (shown.some(el => says(el, '로그아웃', '통합로그아웃', 'logout', 'signout'))) return 'in';
  const entry = shown.find(el => says(el, '통합로그인'));
  if (entry && press) entry.click();
  return entry ? 'entry' : 'none';
}

/** Runs in a page too. The reader keeps a page from printing by itself, unless it finds this note, see `own_chrome.py` of the app. */
function note(theirs) {
  if (theirs) sessionStorage.setItem('bufsTheirs', '1');
  else sessionStorage.removeItem('bufsTheirs');
}

/** Tabs that are about to be closed. A page can still send something then, and nobody holds its requests any more. */
const leaving = new Set();

/**
 * Tells Chrome what to block. Chrome itself keeps these rules, so they also hold where a request is faster than this file.
 * One change after the other. It fails when Chrome does not take them, and then nothing may be lent.
 */
let rules = Promise.resolve();
function guard() {
  rules = rules.catch(() => {}).then(() => {
    const reading = visit?.lent && !visit.theirs, lent = [...visit?.tabs.values() ?? []].filter(tab => !tab.opened).map(tab => tab.id);
    const block = (id, resourceTypes, condition) => ({ id, action: { type: 'block' }, condition: { resourceTypes, ...condition } });
    const fromPortal = { initiatorDomains: ['m.bufs.ac.kr'] };
    return chrome.declarativeNetRequest.updateSessionRules({
      removeRuleIds: [1, 2, 3, 4],
      addRules: [
        // A window that the portal opens can carry a form, and it is noticed only once that is on its way. Nor may a request that
        // belongs to no tab leave.
        reading && block(1, KINDS, { ...fromPortal, excludedTabIds: [...visit.others, ...lent] }),
        // The page itself may send only its own lookup, and `mayGo` decides about that. It decides about a frame too, because a frame
        // that Chrome blocks here loses the form in it.
        reading && lent.length && block(2, KINDS.filter(kind => !['main_frame', 'sub_frame', 'xmlhttprequest'].includes(kind)), {
          tabIds: lent, excludedRequestMethods: ['get', 'head'], excludedRequestDomains: ['rdserver.bufs.ac.kr'],
        }),
        leaving.size && block(3, KINDS, { tabIds: [...leaving] }),
        leaving.size && block(4, KINDS, { ...fromPortal, tabIds: [chrome.tabs.TAB_ID_NONE] }),
      ].filter(Boolean),
    });
  });
  return rules;
}

/** Closes tabs so that nothing leaves them any more. */
async function shut(tabs) {
  for (const { id } of tabs) leaving.add(id);
  await guard().catch(() => {});
  // What Chrome still holds back, it lets go as soon as the tab is gone.
  await Promise.all(tabs.flatMap(tab => [...tab.held ?? []].map(([, held]) => refuse(tab, held))));
  await Promise.all(tabs.map(({ id }) => chrome.tabs.remove(id).catch(() => {}))); // The student has closed it already.
  setTimeout(() => { for (const { id } of tabs) leaving.delete(id); guard().catch(() => {}); }, 10000);
}

const debug = ({ id }, sessionId, method, words) => chrome.debugger.sendCommand({ tabId: id, ...(sessionId ? { sessionId } : {}) }, method, words);
const refuse = (tab, { sessionId, requestId }) => debug(tab, sessionId, 'Fetch.failRequest', { requestId, errorReason: 'Aborted' }).catch(() => {});
/** Every request before it leaves, and every page once it is here. */
const holdEverything = (tab, sessionId) => debug(tab, sessionId, 'Fetch.enable', {
  patterns: [{ urlPattern: '*' }, { urlPattern: '*', resourceType: 'Document', requestStage: 'Response' }],
});
/** Whether Chrome would save this page as a file instead of showing it. */
const isFile = ({ responseHeaders = [] }) => responseHeaders.some(({ name, value }) => /^content-disposition$/i.test(name) && !/^\s*inline/i.test(value));

/** Chrome shows a page of its own for an address that was blocked. The reader wants to know which address that was. */
const meant = frame => frame.unreachableUrl && isBlank(frame.url) ? { ...frame, url: frame.unreachableUrl } : frame;

/** What the server hears of an event. It learns where a request goes, but neither the sign-in nor what the student writes in it. */
function told(method, words) {
  if (method.endsWith('ExtraInfo')) return null; // Only cookies and the headers as they are sent.
  if (method === 'Page.frameNavigated') return { ...words, frame: meant(words.frame) };
  for (const part of ['request', 'response', 'redirectResponse']) {
    if (!words[part]?.headers) continue;
    const { postData, postDataEntries, requestHeaders, headersText, requestHeadersText, headers, ...rest } = words[part];
    words = { ...words, [part]: { ...rest, headers: Object.fromEntries(Object.entries(headers).filter(([name]) => !SECRET.test(name))) } };
  }
  return words;
}

/** The visit that is open. A new one ends it. */
let visit = null;

class Visit {
  /** What is lent, by the number of the tab. */
  tabs = new Map();
  /** What the student had open before. */
  others = [];
  count = 0;
  /** The window, and its tab in which the student signs in. */
  window = 0;
  first = 0;
  entered = false;
  /** Whether the server has the window, and whether the student has the page in it to themselves. */
  lent = false;
  theirs = false;
  /** When the portal has asked for a window that is not there yet. */
  opening = [];

  /**
   * @param {chrome.runtime.Port} port The line to our page. `say` is a message of the protocol, `look` asks whether the student is
   *   signed in, and `show` brings the window to the front.
   */
  constructor(port) {
    this.port = port;
    // Chrome ends a file like this one after half a minute in which nothing happens, and signing in can take longer.
    this.awake = setInterval(() => chrome.runtime.getPlatformInfo(), 20000);
    port.onMessage.addListener(({ say, look, show }) => {
      if (look) this.look(look.show).catch(() => 'gone').then(state => { if (visit === this) port.postMessage({ state }); });
      else if (show) chrome.windows.update(this.window, { focused: true }).catch(() => {});
      else this.hear(JSON.parse(say));
    });
    port.onDisconnect.addListener(() => this.end());
  }

  say(message) {
    if (visit === this) this.port.postMessage({ say: JSON.stringify(message) });
  }

  /** Opens the portal, or shows it again, and says whether the student is signed in there. */
  async look(show) {
    if (!this.window) {
      if (!show) return 'gone';
      const { id, tabs } = await chrome.windows.create({ url: PORTAL + '/Default.aspx', width: 1240, height: 900 });
      Object.assign(this, { window: id, first: tabs[0].id, entered: false });
    } else if (show) await chrome.windows.update(this.window, { focused: true });
    // Chrome refuses this on the sign-in page, because this extension may not go there.
    const found = await chrome.scripting.executeScript({
      target: { tabId: this.first, allFrames: true }, func: lookForSignIn, args: [!this.entered],
    }).catch(() => []);
    this.entered ||= found.some(({ result }) => result === 'entry');
    return found.some(({ result }) => result === 'in') ? 'in' : 'out';
  }

  async hear({ id, method, params = {}, sessionId }) {
    try {
      this.say({ id, sessionId, result: await this.answer(method, params, sessionId) ?? {} });
    } catch (error) {
      let words = { message: String(error.message) };
      try { words = JSON.parse(error.message); } catch { /* Chrome did not say it in its own form. */ }
      this.say({ id, sessionId, error: words });
    }
  }

  async answer(method, params, sessionId) {
    if (sessionId === 'visit') {
      if (method !== 'Lend.turn') throw new Error('Not lent');
      return this.turn(params.theirs === true);
    }
    if (!sessionId) return this.ofTheBrowser(method, params);
    const tab = [...this.tabs.values()].find(tab => tab.session === sessionId || tab.children.has(sessionId));
    if (!tab) throw new Error('Not lent');
    const child = tab.session === sessionId ? '' : sessionId;
    if (method === 'Target.setAutoAttach') {
      return debug(tab, child, method, { autoAttach: true, waitForDebuggerOnStart: true, flatten: true });
    }
    if (method === 'Fetch.enable') return void tab.listening.add(child); // Everything is held already.
    if (!Object.hasOwn(COMMANDS, method) || !COMMANDS[method](params)) throw new Error('Not lent');
    if (method === 'Fetch.continueRequest' || method === 'Fetch.failRequest') {
      const held = tab.held.get(child + params.requestId);
      if (!held) return; // It has been refused already.
      tab.held.delete(child + params.requestId);
      return method === 'Fetch.continueRequest' && this.mayGo(tab, held) ? debug(tab, child, method, params) : refuse(tab, held);
    }
    // In front of the other tabs, but not of what the student is doing in another window.
    if (method === 'Page.bringToFront') return void await chrome.tabs.update(tab.id, { active: true });
    // The student sees a page in the size of their window and picks a file from their own computer.
    const own = { 'Emulation.setDeviceMetricsOverride': 'size', 'Page.setInterceptFileChooserDialog': 'files' }[method];
    if (own && !child) {
      tab[own] = params;
      if (this.theirs) return;
    }
    const result = await debug(tab, child, method, params);
    if (method === 'Page.getFrameTree') result.frameTree.frame = meant(result.frameTree.frame);
    return result;
  }

  async ofTheBrowser(method, { url, targetId }) {
    if (method === 'Target.setAutoAttach') return this.begin();
    if (method === 'Target.createTarget' && url === 'about:blank') {
      const { id } = await chrome.tabs.create({ windowId: this.window, url, active: true });
      return { targetId: (await this.attach(id)).target };
    }
    if (method === 'Target.closeTarget') {
      const tab = [...this.tabs.values()].find(tab => tab.target === targetId);
      if (tab) await shut([tab]);
      return { success: !!tab };
    }
    if (!Object.hasOwn(OF_THE_BROWSER, method)) throw new Error('Not lent');
    return OF_THE_BROWSER[method];
  }

  /** From here on the server has the window. The student goes back to the page where they have asked. */
  async begin() {
    if (this.lent) return;
    // The server has asked before, but the page may just load again.
    for (let left = 20; await this.look(false) !== 'in'; left--) {
      if (!left) throw new Error('Not lent');
      await new Promise(done => setTimeout(done, 250));
    }
    this.others = (await chrome.tabs.query({})).map(tab => tab.id).filter(id => id !== this.first);
    this.lent = true;
    await this.attach(this.first);
    const { windowId } = this.port.sender?.tab ?? {};
    if (windowId) await chrome.windows.update(windowId, { focused: true }).catch(() => {});
  }

  async attach(id, opened = false) {
    const tab = {
      id, opened, session: `tab-${++this.count}`, target: '', at: '', children: new Set(), listening: new Set(), held: new Map(),
    };
    this.tabs.set(id, tab);
    await guard();
    await chrome.debugger.attach({ tabId: id }, '1.3');
    await holdEverything(tab, '');
    // Says from now on where the tab goes.
    await debug(tab, '', 'Page.enable');
    const { targetInfo } = await debug(tab, '', 'Target.getTargetInfo');
    tab.target = targetInfo.targetId;
    if (!this.stays(tab, targetInfo.url)) throw new Error('Not lent');
    this.say({
      method: 'Target.attachedToTarget',
      params: { sessionId: tab.session, targetInfo: { ...targetInfo, attached: true }, waitingForDebugger: false },
    });
    return tab;
  }

  /** Whether the tab is still lent on this page. */
  stays(tab, url) {
    tab.at = url.split('#')[0];
    if (onPortal(url) || isBlank(url)) return true;
    this.letGo(tab);
    return false;
  }

  /** Whether a request may leave. A lookup of the portal sends its page back to where it came from. */
  mayGo(tab, { sessionId, networkId, request, resourceType, frameId }) {
    if (this.theirs || request.url === PRINTER) return true;
    // The reader lets go what it does not know. That is above all a file that a page saves.
    if (!networkId) return false;
    if (['GET', 'HEAD'].includes(request.method)) return onPortal(request.url);
    return !sessionId && frameId === tab.target && request.url === tab.at && ['Document', 'XHR', 'Fetch'].includes(resourceType);
  }

  /** The student gets the page to themselves, or the server gets it back. */
  async turn(theirs) {
    this.theirs = theirs;
    await guard();
    for (const tab of this.tabs.values()) {
      // A page with an open message box answers only once the student has closed that, so nobody waits for it.
      const set = (method, words) => debug(tab, '', method, words).catch(() => {});
      if (tab.size && theirs) set('Emulation.clearDeviceMetricsOverride');
      else if (tab.size) set('Emulation.setDeviceMetricsOverride', tab.size);
      if (tab.files) set('Page.setInterceptFileChooserDialog', theirs ? { enabled: false } : tab.files);
      chrome.scripting.executeScript({ target: { tabId: tab.id }, func: note, args: [theirs] }).catch(() => {});
    }
  }

  onEvent({ tabId, sessionId = '' }, method, params) {
    const tab = this.tabs.get(tabId);
    if (!tab) return;
    if (method === 'Target.attachedToTarget') {
      tab.children.add(params.sessionId);
      if (params.targetInfo.type === 'iframe') holdEverything(tab, params.sessionId).catch(() => {});
    }
    if (method === 'Target.detachedFromTarget') tab.children.delete(params.sessionId);
    if (method === 'Page.windowOpen') this.opening.push(Date.now());
    // Neither a new window nor a file has a request that the server could notice in time.
    if (this.theirs && ['Page.windowOpen', 'Page.downloadWillBegin'].includes(method)) {
      this.say({ sessionId: 'visit', method: 'Lend.sent', params: { url: params.url || 'about:blank' } });
    }
    if (method === 'Fetch.requestPaused') {
      const held = { ...params, sessionId };
      if (params.responseStatusCode || params.responseErrorReason) {
        // Nobody else hears of this second stop. A file with somebody's records must not stay on a computer that others use too.
        if (!this.theirs && isFile(params)) refuse(tab, held);
        else debug(tab, sessionId, 'Fetch.continueRequest', { requestId: params.requestId }).catch(() => {});
        return;
      }
      // The tab leaves the portal, above all for the sign-in page. It is given back before that page is there, so nothing of ours can
      // be in it. Chrome lets the request go then.
      if (this.theirs && !sessionId && params.frameId === tab.target && params.resourceType === 'Document' && !onPortal(params.request.url)) {
        return this.letGo(tab);
      }
      if (!this.mayGo(tab, held)) refuse(tab, held);
      else if (tab.listening.has(sessionId)) tab.held.set(sessionId + params.requestId, held);
      else return void debug(tab, sessionId, 'Fetch.continueRequest', { requestId: params.requestId }).catch(() => {});
    }
    const words = told(method, params);
    if (words) this.say({ sessionId: sessionId || tab.session, method, params: words });
    if (method === 'Page.frameNavigated' && !params.frame.parentId && !sessionId) this.stays(tab, params.frame.url);
  }

  /** The server has nothing more to do with this tab, and it stays open. */
  letGo(tab) {
    if (tab.id === this.first) this.first = 0;
    this.lost(tab.id);
    chrome.debugger.detach({ tabId: tab.id }).catch(() => {});
  }

  lost(id) {
    if (id === this.first && !this.lent) this.window = this.first = 0;
    const tab = this.tabs.get(id);
    if (!tab) return;
    this.tabs.delete(id);
    this.say({ method: 'Target.detachedFromTarget', params: { sessionId: tab.session, targetId: tab.target } });
  }

  /** A press on "Cancel" in Chrome's own bar takes every tab away from us. What the student has to themselves stays open. */
  onDetach(id) {
    const tab = this.tabs.get(id);
    this.lost(id);
    if (tab && !this.theirs) shut([{ id }]);
  }

  /**
   * A window that the portal opens belongs to the visit too. Chrome calls the tab in front its opener. That can be one of the
   * student's own, so the page's wish for a window counts as well. Chrome can refuse a wish, and then it is soon forgotten.
   */
  onOpened({ id, openerTabId }) {
    if (!this.lent) return;
    this.opening = this.opening.filter(at => at > Date.now() - 10000);
    if (this.opening.shift() || this.tabs.has(openerTabId)) return void this.attach(id, true).catch(() => this.lost(id));
    this.others.push(id);
    guard().catch(() => {});
  }

  /** The visit is over. A page that the student has to themselves stays open, and everything else goes. */
  end() {
    if (visit !== this) return;
    visit = null;
    clearInterval(this.awake);
    this.port.disconnect();
    const tabs = [...this.tabs.values()];
    if (this.theirs) for (const { id } of tabs) chrome.debugger.detach({ tabId: id }).catch(() => {});
    else shut(this.first && !this.tabs.has(this.first) ? [...tabs, { id: this.first }] : tabs);
    guard().catch(() => {});
  }
}

chrome.debugger.onEvent.addListener((source, method, params) => {
  if (!leaving.has(source.tabId)) visit?.onEvent(source, method, params);
  // The page asks whether it may be left. It has been given up already.
  else if (method === 'Page.javascriptDialogOpening') {
    debug({ id: source.tabId }, source.sessionId, 'Page.handleJavaScriptDialog', { accept: true }).catch(() => {});
  }
});
chrome.debugger.onDetach.addListener(({ tabId }) => visit?.onDetach(tabId));
chrome.tabs.onRemoved.addListener(id => visit?.lost(id));
chrome.tabs.onCreated.addListener(tab => visit?.onOpened(tab));
chrome.runtime.onConnectExternal.addListener(port => {
  visit?.end();
  visit = new Visit(port);
});
// Chrome keeps the rules of a visit that ended together with this file, for example when the extension was loaded again.
guard().catch(() => {});
