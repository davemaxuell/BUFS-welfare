'use strict';

wireNotices();
wireComposer();
wireControls();
wireRecent();
wireProfile();
wireNoticeFilter();

setInterval(() => isRunning() && paintWait(), 1000);
showScene();
wireSideMenu();
wireDates();
magnifySites();
bounceAtEnds();

window.addEventListener('popstate', () => location.reload());
window.addEventListener('pageshow', (event) => { if (event.persisted) location.reload(); });
// The privacy page has deleted everything, so this page may not go on showing it.
new BroadcastChannel('forget').onmessage = () => {
  // A tab that nobody sees can be slow and save something a moment too late. On its way out it would save the seen notices again.
  store.write = () => {};
  try {
    for (const name of Object.keys(localStorage)) if (name.startsWith('playground.')) localStorage.removeItem(name);
    sessionStorage.clear();
  } catch {}
  location.replace('/');
};
window.addEventListener('portal-composer', () => paintComposer(words(), viewOf()));
window.addEventListener('portal-closed', () => {
  paintComposer(words(), viewOf());
  input.focus({ preventScroll: true });
});
render();
restore();
loadNotices();
AcademicCalendar.start(render);
loadProfile().then(loadLabels);
