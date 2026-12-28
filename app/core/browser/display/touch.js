// Fingers on the picture, as on any page: a tap clicks, one finger scrolls, and holding first selects or drags.
// noVNC knows these gestures, but it scrolls with two fingers and drags with one, so they are told to it here.
const HOLD = 500, SLACK = 10;
// How far one step of a mouse wheel scrolls a page in Chromium, and how far noVNC wants a gesture to go for one step.
const STEP = 53, GESTURE = 50;

export function touch(area, { scale, began, tapped }) {
  let finger, timer, glide;
  const canvas = () => area.querySelector('canvas');
  function tell(name, type, x, y, moved = 0, across = 0) {
    canvas()?.dispatchEvent(new CustomEvent(name, {
      detail: { type, clientX: x, clientY: y, magnitudeX: across, magnitudeY: moved },
    }));
  }
  function scroll(dx, dy) {
    finger.across += dx;
    finger.moved += dy;
    const by = GESTURE / (STEP * scale());
    tell('gesturemove', 'twodrag', finger.x, finger.y, finger.moved * by, finger.across * by);
  }
  function stop() {
    clearTimeout(timer);
    cancelAnimationFrame(glide);
  }
  function start(event) {
    stop();
    const { clientX: x, clientY: y } = event.touches[0];
    if (event.touches.length > 1) {
      if (finger?.kind === 'hold') tell('gestureend', 'longpress', finger.lastX, finger.lastY);
      finger = null;
      return;
    }
    finger = { x, y, lastX: x, lastY: y, at: event.timeStamp, speed: 0, moved: 0, across: 0, kind: '' };
    began(x, y);
    timer = setTimeout(() => {
      finger.kind = 'hold';
      tell('gesturestart', 'longpress', x, y);
    }, HOLD);
  }
  function move(event) {
    if (!finger) return;
    const { clientX: x, clientY: y } = event.touches[0];
    if (!finger.kind) {
      if (Math.hypot(x - finger.x, y - finger.y) < SLACK) return;
      stop();
      finger.kind = 'scroll';
      tell('gesturestart', 'twodrag', finger.x, finger.y);
    }
    if (finger.kind === 'hold') tell('gesturemove', 'longpress', x, y);
    else {
      const time = Math.max(1, event.timeStamp - finger.at);
      finger.speed = 0.6 * finger.speed + 0.4 * (y - finger.lastY) / time;
      scroll(x - finger.lastX, y - finger.lastY);
    }
    Object.assign(finger, { lastX: x, lastY: y, at: event.timeStamp });
  }
  function end(event) {
    stop();
    if (!finger) return;
    const { kind, x, y, lastX, lastY } = finger;
    if (kind === 'hold') tell('gestureend', 'longpress', lastX, lastY);
    else if (kind === 'scroll') {
      // A flick runs on for a moment.
      let { speed } = finger, before = performance.now();
      if (event.timeStamp - finger.at > 60) speed = 0;
      const run = now => {
        const time = now - before;
        before = now;
        speed *= Math.exp(-time / 325);
        if (Math.abs(speed) < 0.05) return;
        scroll(0, speed * time);
        glide = requestAnimationFrame(run);
      };
      glide = requestAnimationFrame(run);
      return;
    } else if (event.type === 'touchend') {
      tell('gesturestart', 'onetap', x, y);
      tell('gestureend', 'onetap', x, y);
      tapped(x, y);
    }
    finger = null;
  }
  for (const [name, handle] of [['touchstart', start], ['touchmove', move], ['touchend', end], ['touchcancel', end]]) {
    area.addEventListener(name, event => {
      if (event.target !== canvas()) return;
      event.preventDefault();
      event.stopPropagation();
      if (handle !== end || !event.touches.length) handle(event);
    }, { capture: true, passive: false });
  }
}
