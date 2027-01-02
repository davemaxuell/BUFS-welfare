'use strict';

/** Run a short loop inside an inert shadow tree. IDs, styles and clicks stay separate from the working app. */
const WelcomePlayer = (() => {
  const host = $('#welcome-demo');
  let ready, current, paused;
  const fit = new ResizeObserver(() => {
    if (!current) return;
    const { screen, frames, animations } = current;
    const width = screen.offsetWidth;
    if (!width || !host.clientHeight) return;
    screen.style.scale = Math.min(host.clientWidth / width, host.clientHeight / screen.offsetHeight);
    // Enlarging a demo on a phone also reflows the example itself. Keep the cursor on its new target.
    if (frames.length > 1 && width !== current.width) {
      current.width = width;
      const time = animations[0]?.currentTime;
      animations.splice(0).forEach(animation => animation.cancel());
      animate(current);
      // If the student navigates while paused, leave the result on screen.
      const position = time ?? (paused ? animations[0].effect.getTiming().duration * .8 : 0);
      animations.forEach(animation => { animation.currentTime = position; });
    }
  });

  function prepare() {
    const tree = host.attachShadow({ mode: 'open' });
    tree.append($('body > svg[hidden]').cloneNode(true));
    // Reuse the page's stylesheets and icons, including those of the private cards. No second page or session.
    const sheets = [...document.querySelectorAll('head link[rel="stylesheet"]')].map(link => link.cloneNode());
    sheets.push($('#welcome-styles').content.querySelector('link').cloneNode());
    return Promise.all(sheets.map(link => new Promise(resolve => {
      link.onload = link.onerror = resolve;
      tree.append(link);
    })));
  }

  function clear(blend = false) {
    fit.disconnect();
    if (!current) return;
    const view = current;
    current = null;
    if (view.previous) discard(view.previous);
    view.previous = null;
    if (blend && view.screen.isConnected) {
      // Freeze the old view over the next one. A second tap discards it straight away.
      view.animations.forEach(animation => animation.pause());
      return view;
    }
    discard(view);
  }

  function discard(view) {
    view.animations.forEach(animation => animation.cancel());
    view.screen.remove();
  }

  function pause(value) {
    paused = value;
    current?.animations.forEach(animation => value ? animation.pause() : animation.play());
  }

  function animate({ screen, frames, animations, advance }) {
    const duration = advance ? 2400 : 3200 + frames.length * 1800;
    // Keep fades equally long in a short clip and in a full example.
    const fade = uiMotion.regular / duration;
    function loop(node, keyframes, easing = 'linear') {
      const motion = node.animate(keyframes, { duration, iterations: advance ? 1 : Infinity, easing, fill: 'forwards' });
      animations.push(motion);
      if (paused) motion.pause();
      return motion;
    }

    // Measure the actual buttons after layout. Localized labels move the targets.
    const area = screen.getBoundingClientRect();
    const scale = screen.offsetWidth / area.width;
    const moves = [];
    const starts = {
      2: [0, .43, 1],
      3: [0, .27, .54, 1],
      4: [0, .16, .38, .62, 1],
    }[frames.length];
    frames.forEach(({ node, target }, i) => {
      const from = starts[i], to = starts[i + 1];
      const button = target && node.querySelector(target);
      const rect = button && button.getBoundingClientRect();
      // The next view fades over the previous one so the window never flashes blank.
      if (i) loop(node, [
        { offset: from, opacity: 0, translate: '0 4px', easing: uiMotion.glide },
        { offset: from + fade, opacity: 1, translate: '0 0' },
        { offset: to === 1 ? 1 - fade : to + fade, opacity: 1 },
        { offset: Math.min(1, to + fade + .01), opacity: advance ? 1 : 0 },
      ]);
      const typing = node.querySelector('[data-typing]');
      if (typing) loop(typing, [
        { offset: from, clipPath: 'inset(0 100% 0 0)', easing: 'steps(24)' },
        { offset: from + .16, clipPath: 'inset(0)' },
      ]);
      if (!button || i === frames.length - 1) return;
      const x = (rect.left - area.left + rect.width * .58) * scale;
      const y = (rect.top - area.top + rect.height * .56) * scale;
      const transform = 'translate(' + x + 'px,' + y + 'px)';
      moves.push(
        { offset: to - .11, transform, opacity: 1 },
        { offset: to - .07, transform, opacity: 1 },
        { offset: to - .045, transform: transform + ' scale(.76)', opacity: 1 },
        { offset: to - .01, transform, opacity: 1, easing: uiMotion.glide },
      );
      loop(button, [
        { offset: to - .09, boxShadow: '0 0 0 0 transparent' },
        { offset: to - .05, boxShadow: '0 0 0 4px var(--bg-alpha-pressed)' },
        { offset: to, boxShadow: '0 0 0 0 transparent' },
      ]);
    });
    moves.unshift({ offset: 0, transform: 'translate(245px, 250px)', opacity: 0, easing: uiMotion.glide });
    moves.push({ ...moves.at(-1), offset: starts[frames.length - 1] + .04, opacity: 0 });
    moves.push({ ...moves.at(-1), offset: 1 });
    const cursor = loop(screen.querySelector('.demo-cursor'), moves);
    if (advance) cursor.onfinish = () => {
      // Resizing or leaving the slide can replace a clip before its finish event arrives.
      if (current?.animations === animations && animations.includes(cursor) && !paused) advance();
    };
  }

  function show(key, advance) {
    const previous = clear(uiMotion.allowed && !paused);
    ready ??= prepare();
    const scenes = WelcomeExamples.frames(key);
    // The combined demo cuts straight to each action and its result. Build only the current clip.
    const frames = !uiMotion.allowed ? scenes.slice(-1) : advance ? scenes.slice(-2) : scenes;
    const screen = h('div', { className: 'walkthrough' }, ...frames.map(frame => frame.node));
    if (frames.length > 1) screen.append(h('div', { className: 'demo-cursor' }));
    const example = { screen, frames, animations: [], advance, previous };
    screen.dataset.feature = key;
    current = example;
    ready.then(() => {
      if (current !== example) return;
      host.shadowRoot.insertBefore(screen, previous?.screen ?? null);
      if (previous) {
        const fade = previous.screen.animate({ opacity: [1, 0] }, { duration: uiMotion.regular, easing: uiMotion.glide });
        previous.animations.push(fade);
        fade.onfinish = () => {
          discard(previous);
          example.previous = null;
        };
      }
      fit.observe(host);
      fit.observe(screen);
    });
  }

  return { show, clear, pause };
})();
