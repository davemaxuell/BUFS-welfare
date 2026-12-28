'use strict';

// The official sites magnify like the macOS Dock. As the mouse comes near, or keyboard focus lands on an icon, the
// icons there grow and their slots widen, so the neighbours slide aside; a spring carries each icon to its size, so
// the row glides. Closeness is measured from where the icons rest, not where they have grown to, or the row would
// chase its own growth.
function magnifySites() {
  const PEAK = 1.7; // zoom right under the mouse: 18px icons reach 31px, still inside the 40px row
  const REACH = 2.6; // slots away from the mouse at which an icon stops growing
  const NEAR = 32; // px above or below the row at which growing begins
  const STIFFNESS = 990, DAMPING = 54; // a 0.2 s spring just short of critical: it settles without a bounce
  const motion = matchMedia('(prefers-reduced-motion: no-preference)');
  const mouse = matchMedia('(hover: hover) and (pointer: fine)');
  const rows = [...document.querySelectorAll('.home-sites .sites, .dock .sites')].map((list) => {
    const links = [...list.querySelectorAll('a')];
    return { list, links, zoom: links.map(() => 1), speed: links.map(() => 0) };
  });
  let pointer = null;
  let focused = null;
  let frame = 0;
  let last = 0;

  function goals({ list, links }) {
    const key = links.indexOf(focused);
    const byMouse = pointer && mouse.matches;
    if (!motion.matches || (!byMouse && key < 0) || !list.getClientRects().length) return links.map(() => 1);
    const style = getComputedStyle(list);
    const gap = parseFloat(style.columnGap);
    const site = parseFloat(style.getPropertyValue('--site'));
    const step = site + gap;
    const box = list.getBoundingClientRect();
    const rest = (i) => box.left + box.width / 2 + (i - (links.length - 1) / 2) * step;
    // The magnified slots together widen the row by about REACH resting slots times (peak - 1); keep that inside the row.
    const peak = Math.min(PEAK, 1 + Math.max(0, box.width - links.length * step + gap) / (REACH * site));
    const around = (x, near) => links.map((_, i) => {
      const t = Math.min(1, Math.abs(x - rest(i)) / (REACH * step));
      return 1 + (peak - 1) * near * (1 + Math.cos(Math.PI * t)) / 2;
    });
    const zooms = [];
    if (key >= 0) zooms.push(around(rest(key), 1));
    if (byMouse) {
      const away = Math.max(0, box.top + parseFloat(style.paddingTop) - pointer.y, pointer.y - box.bottom + parseFloat(style.paddingBottom));
      zooms.push(around(pointer.x, Math.max(0, 1 - away / NEAR) ** 2));
    }
    return links.map((_, i) => Math.max(...zooms.map((zoom) => zoom[i])));
  }

  function tick(now) {
    const dt = last ? Math.min((now - last) / 1000, 1 / 30) : 1 / 60;
    const targets = rows.map(goals);
    let moving = false;
    rows.forEach((row, r) => row.links.forEach((link, i) => {
      const goal = targets[r][i];
      row.speed[i] += (STIFFNESS * (goal - row.zoom[i]) - DAMPING * row.speed[i]) * dt;
      row.zoom[i] += row.speed[i] * dt;
      if (Math.abs(goal - row.zoom[i]) < 5e-4 && Math.abs(row.speed[i]) < 5e-3) {
        row.zoom[i] = goal;
        row.speed[i] = 0;
      } else {
        moving = true;
      }
      if (row.zoom[i] === 1) link.style.removeProperty('--zoom');
      else link.style.setProperty('--zoom', row.zoom[i].toFixed(4));
    }));
    last = moving ? now : 0;
    frame = moving ? requestAnimationFrame(tick) : 0;
  }

  const wake = () => { frame ||= requestAnimationFrame(tick); };
  document.addEventListener('pointermove', (event) => {
    if (event.pointerType !== 'mouse') return;
    pointer = { x: event.clientX, y: event.clientY };
    wake();
  }, { passive: true });
  document.addEventListener('pointerout', (event) => {
    if (event.relatedTarget) return;
    pointer = null;
    wake();
  });
  // Only keyboard focus magnifies. A click focuses the link too, but the mouse is already magnifying it.
  document.addEventListener('focusin', (event) => {
    focused = event.target.matches('.sites a:focus-visible') ? event.target : null;
    wake();
  });
  document.addEventListener('focusout', () => {
    focused = null;
    wake();
  });
  // The row can move under a still mouse when the page scrolls or the conversation grows.
  addEventListener('scroll', wake, { passive: true, capture: true });
  motion.addEventListener('change', wake);
  mouse.addEventListener('change', wake);
}

// The ends of the recent chats list stretch like a rubber band, as a list in a phone app does. The notices and the
// conversation stop dead at their ends: the user asked for no bounce there. A wheel
// step that pushes on an end, or that carries the scroll past one, flings the content out, and it snaps straight back
// without swinging past the edge. Quick steps build on each other, each against more resistance, so there is no wall to
// hit. Pressing the mouse and dragging the content past an end pulls it out
// against the same resistance as on iOS, and the moment the mouse lets go it snaps back.
// This is for a mouse or a touchpad; a touch screen keeps its own overscroll. What moves is the scrolled box inside a
// frame that clips it (the menu section), never the content inside the box: that would change how
// far the box scrolls, and its scroll position would jump. The box has a layer of its own and the clip stays on
// (student-page.css), so a bounce only moves a layer: nothing is laid out or painted again, and no frame is dropped.
function bounceAtEnds() {
  // 1/s, how fast the content comes back. Flung out, it rides a critically damped spring of this rate until it turns.
  // From then on, and from the moment the mouse lets go, the gap shrinks by e every 1/W s: it starts back at full speed,
  // a third of the way in the first frame, and slows into the edge without passing it. Far quicker than iOS's spring
  // (10) on purpose, a snap rather than a drift.
  const W = 28;
  const C = 0.55; // iOS's rubber band constant, the share of a short pull past an end that the content follows
  const KICK = 1.8 * W; // 1/s, how hard a wheel step flings the content, so one 100px notch carries it about 33px out
  const FRESH = 800; // ms after a wheel step within which arriving at an end is the student's doing, not the app's
  const motion = matchMedia('(prefers-reduced-motion: no-preference) and (forced-colors: none)');
  const mouse = matchMedia('(hover: hover) and (pointer: fine)');
  const live = () => motion.matches && mouse.matches;
  // At its end the list hands the wheel on to the menu around it. It bounces only when the menu has nowhere to go either.
  const menu = $('#notice-panel');
  const menuGoesOn = (way) => (way > 0 ? menu.scrollTop > 1 : menu.scrollTop + menu.clientHeight < menu.scrollHeight - 1);
  // How far the content goes when pulled `pull` px past an end of a box `dim` px tall, as on iOS. The further the pull,
  // the less the content follows, and it never goes as far as dim. unrubber is the pull that takes the content `out` px.
  const rubber = (pull, dim) => dim * (1 - 1 / (pull * C / dim + 1));
  const unrubber = (out, dim) => dim / C * out / (dim - out);
  const elastic = (list) => {
    let x = 0; // px the content sits past an end, positive pulled down past the top, negative pushed up past the bottom
    let v = 0; // px/s the content moves at, 0 while the mouse holds it
    let then = 0;
    let frame = 0;
    let drag = null; // { id, y, way } while the mouse holds the content; way is 1 pulling down, -1 up, 0 not yet
    let wheeledAt = -Infinity; // when a wheel step last came in
    let aim = null; // where the wheel steps in flight are taking the scroll, past an end when they overshoot it
    let swallow = false; // the click that ends a pull is not a click on what lies under the mouse
    // A pixel of slack: on a scaled screen a box can stop a fraction of a pixel short of its last position.
    const atTop = () => list.scrollTop <= 1;
    const atBottom = () => list.scrollTop + list.clientHeight >= list.scrollHeight - 1;
    // Once a frame the content moves toward rest, unless the mouse holds it, and at rest the loop stops. Out past an end
    // and not heading further out, it heads home at -W * x; on that path the spring keeps it there.
    const tick = (now) => {
      const free = !drag?.way;
      if (free) {
        if (x && x * v <= 0) v = -W * x;
        const dt = then ? Math.min((now - then) / 1000, 1 / 30) : 1 / 60;
        const b = v + W * x, e = Math.exp(-W * dt);
        x = (x + b * dt) * e;
        v = (v - W * b * dt) * e;
      }
      if (free && Math.abs(x) < 0.2 && Math.abs(v) < 5) {
        x = v = then = frame = 0;
        list.style.translate = '';
        return;
      }
      list.style.translate = `0 ${x}px`;
      then = now;
      frame = requestAnimationFrame(tick);
    };
    const wake = () => { frame ||= requestAnimationFrame(tick); };
    // A wheel step flings the content by as much as pulling it px further would stretch it, so the further out the
    // content already is, the less a step adds. A step that finds the content on its way home catches it first.
    const push = (way, px) => {
      if (drag?.way || !live() || menuGoesOn(way)) return;
      const dim = list.clientHeight, out = Math.max(0, way * x);
      if (way * v < 0) v = 0;
      v += way * (rubber(unrubber(out, dim) + px, dim) - out) * KICK;
      wake();
    };

    // Wheel steps that overshoot an end push on it once the scroll gets there, by as much as they overshoot it.
    list.addEventListener('scroll', () => {
      if (aim === null || performance.now() - wheeledAt > FRESH) return;
      const beyond = Math.max(-aim, aim - (list.scrollHeight - list.clientHeight));
      if (beyond > 0 && (aim < 0 ? atTop() : atBottom())) {
        push(aim < 0 ? 1 : -1, beyond);
        aim = null;
      }
    }, { passive: true });
    // Every wheel step that pushes on an end it has already reached flings the content. A step heading for an end adds
    // to where the steps before it are taking the scroll, since a browser that scrolls smoothly is still easing toward
    // them. A step the other way starts over from where the scroll is.
    list.addEventListener('wheel', (event) => {
      if (!live() || event.ctrlKey || !event.deltaY) return;
      const now = performance.now(), down = event.deltaY > 0, top = list.scrollTop;
      const step = Math.abs(event.deltaY) * (event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? list.clientHeight : 1);
      if (now - wheeledAt > FRESH) aim = null;
      wheeledAt = now;
      if (down ? atBottom() : atTop()) push(down ? -1 : 1, step);
      else aim = down ? Math.max(aim ?? top, top) + step : Math.min(aim ?? top, top) - step;
    }, { passive: true });

    // Dragging with the mouse: past an end the content follows, held back more the further it goes.
    list.addEventListener('pointerdown', (event) => {
      swallow = false;
      if (event.pointerType !== 'mouse' || event.button !== 0 || !live()) return;
      if (event.target.closest('textarea, input, select, [contenteditable]')) return;
      const box = list.getBoundingClientRect();
      if (event.clientX > box.left + list.clientLeft + list.clientWidth) return; // its scrollbar
      drag = { id: event.pointerId, y: event.clientY, way: 0 };
    });
    list.addEventListener('pointermove', (event) => {
      if (!drag || event.pointerId !== drag.id) return;
      const dim = list.clientHeight;
      if (!drag.way) {
        const dy = event.clientY - drag.y;
        if (Math.abs(dy) < 4) return;
        drag.way = dy > 0 && atTop() ? 1 : dy < 0 && atBottom() ? -1 : 0;
        if (!drag.way) {
          drag = null; // dragging into the content: it selects text, as it always has
          return;
        }
        // A bounce under way counts as pull already made, so catching one does not jump.
        drag.y = event.clientY - drag.way * (drag.way * x > 0 ? unrubber(Math.abs(x), dim) : 0);
        v = 0;
        list.setPointerCapture(event.pointerId);
        getSelection()?.removeAllRanges();
        wake();
      }
      x = drag.way * rubber(Math.max(0, (event.clientY - drag.y) * drag.way), dim);
    });
    // Let go, the content heads home on the next frame (tick), even if the mouse was still moving out.
    const release = (event) => {
      if (!drag || event.pointerId !== drag.id) return;
      if (drag.way) swallow = Math.abs(x) > 3;
      drag = null;
    };
    for (const type of ['pointerup', 'pointercancel', 'lostpointercapture']) list.addEventListener(type, release);
    list.addEventListener('click', (event) => {
      if (!swallow) return;
      swallow = false;
      event.preventDefault();
      event.stopPropagation();
    }, true);
    list.addEventListener('dragstart', (event) => {
      if (drag) event.preventDefault(); // a link or picture under the mouse is not dragged away instead
    });
    list.addEventListener('selectstart', (event) => {
      if (drag?.way) event.preventDefault(); // nothing is selected while the content is pulled
    });
  };
  elastic($('#recent-disclosure .notice-body'));
}
