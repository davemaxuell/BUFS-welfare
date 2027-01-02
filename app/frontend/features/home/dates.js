'use strict';

/** Where the student's dates show: the calendar and the 곧 마감 strip. */
function paintDates() {
  AcademicCalendar.paint(state.lang, state.saved, state.followed);
  ClosingSoon.paint(state.lang, state.saved, state.followed);
  TaskDashboard.paint();
}
// "Tomorrow" must not outlive the day, nor "today at 10:00" the hour, on a page left open or a laptop that slept.
const moment = () => JSON.stringify([AcademicCalendar.today(), datesOver([...state.notices.items, ...state.saved])]);
let paintedMoment = moment();
function turnMoment() {
  TaskDashboard.paint();
  const now = moment();
  if (paintedMoment === now) return;
  paintedMoment = now;
  render();
}
function dismissClosingSoon() {
  const strip = $('#closing-soon');
  const animate = uiMotion.allowed && strip.checkVisibility();
  const campus = animate ? $('.campus:not([hidden])') : null;
  const campusWasHidden = campus ? !campus.getBoundingClientRect().height : false;
  const movers = animate ? [...document.querySelectorAll('.campus:not([hidden]), .hero-title, .hero .intro, #dock, .examples, .home-sites')] : [];
  const before = movers.map((node) => node.getBoundingClientRect().top);

  ClosingSoon.dismiss();
  paintDates();

  if (animate) {
    if (campusWasHidden && campus.getBoundingClientRect().height) {
      campus.animate(
        [
          { opacity: 0, transform: 'translate3d(0, -6px, 0)' },
          { opacity: 1, transform: 'translate3d(0, 0, 0)' },
        ],
        { duration: uiMotion.regular, easing: uiMotion.glide },
      );
    }
    movers.forEach((node, i) => {
      const dy = before[i] - node.getBoundingClientRect().top;
      if (Math.abs(dy) > 1) {
        node.animate(
          [{ transform: `translate3d(0, ${dy}px, 0)` }, { transform: 'translate3d(0, 0, 0)' }],
          { duration: uiMotion.regular, easing: uiMotion.glide },
        );
      }
    });
  }
}

function wireDates() {
  TaskDashboard.start();
  setInterval(turnMoment, 60_000);
  document.addEventListener('visibilitychange', turnMoment);
  window.addEventListener('storage', (event) => {
    if (event.key === 'playground.closingDismissed') {
      ClosingSoon.sync();
      paintDates();
      return;
    }
    if (event.key !== 'playground.saved' && event.key !== null) return;
    if (event.key === null) ClosingSoon.sync();
    state.saved = readSaved();
    render();
  });
  $('#closing-soon').addEventListener('click', (event) => {
    if (event.target.closest('#closing-retry')) {
      AcademicCalendar.retry();
    } else if (event.target.closest('#closing-dismiss')) {
      dismissClosingSoon();
      if (event.detail === 0 || !root.hasAttribute('data-pointer')) input.focus({ preventScroll: true });
      return;
    }
    if (event.target.closest('#closing-more')) {
      ClosingSoon.toggle();
      paintDates();
      return;
    }
    const day = event.target.closest('[data-calendar-show]')?.dataset.calendarShow;
    if (!day) return;
    if (menuToggle.getAttribute('aria-expanded') === 'false') menuToggle.click();
    const { section } = MENU.calendar;
    AcademicCalendar.show(day);
    // Opened at once: during the slide the browser would scroll along and carry the calendar out of view.
    section.classList.add('keep');
    section.open = true;
    section.getBoundingClientRect();
    section.classList.remove('keep');
    $(`[data-calendar-day="${day}"]`).focus({ preventScroll: true });
    // Beside the chat the menu scrolls. On a phone the page does, and the calendar fills it.
    if (wide.matches) $('#notice-panel').scrollTo({ top: section.offsetTop, behavior: uiMotion.scroll });
    else scrollTo({ top: 0, behavior: 'instant' });
  });

}
