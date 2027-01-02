'use strict';

wireNotices();
NoticeWatches.start();
wireComposer();
DailyLimit.start();
wireControls();
wireRecent();
wireNavigation();
WelcomeTour.start();
wireProfile();
wireSignIn();
DeveloperMode.start();
wireNoticeFilter();

setInterval(() => {
  if (isRunning()) paintWait();
  // A block has just ended, or a card has just heard of one.
  if (isBlocked() !== root.hasAttribute('data-blocked')) render();
}, 1000);
showScene();
wireSideMenu();
wireDates();
magnifySites();
bounceAtEnds();

window.addEventListener('pageshow', (event) => { if (event.persisted) location.reload(); });
// The tabs of a browser tell each other when somebody has signed in, has signed out, or has deleted everything on the privacy
// page. No tab may go on showing what belongs to a student who is not signed in here any more.
const tabs = new BroadcastChannel('forget');
const openedFor = root.dataset.account; // the page itself says `out` as soon as the server refuses something
tabs.onmessage = ({ data }) => {
  const { account } = data;
  if (account && account === root.dataset.account) return; // one more tab of the same student
  if (account && [account, 'out'].includes(openedFor)) {
    keepWriting();
    return location.reload();
  }
  // On its way out the page saves what was changed in the profile. That would land in the profile of the next student.
  state.profile.saved = null;
  try {
    if (data === 'everything') {
      // A tab that nobody sees can be slow and save something a moment too late. On its way out it would save the seen notices again.
      store.write = () => {};
      for (const name of Object.keys(localStorage)) if (name.startsWith('playground.')) localStorage.removeItem(name);
    }
    sessionStorage.clear();
  } catch {}
  root.hidden = true; // the browser can ask first whether to throw a half-filled form away, and "Cancel" would leave all this in view
  location.replace('/');
};
if (root.dataset.account && !signedOut()) tabs.postMessage({ account: root.dataset.account });
window.addEventListener('portal-composer', () => paintComposer(words(), viewOf()));
window.addEventListener('portal-closed', () => {
  paintComposer(words(), viewOf());
  input.focus({ preventScroll: true });
});
render();
restore().then(backFromGoogle).then(WelcomeTour.offer);
loadNotices();
ApplicationPlans.load();
AcademicCalendar.start(render);
loadProfile().then(loadLabels);
