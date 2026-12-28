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
