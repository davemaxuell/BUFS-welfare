# Overscroll bounce follows phone apps (Bug fix playbook)

Goal: when the conversation or a menu list is scrolled to its end, the bounce and the snap back move like a phone app's list (iOS rubber band), not like a canned keyframe bump.

- [x] 1. Reproduce it yourself on the matching surface via the driver skill (Non-negotiables), even when a debug or instrumentation protocol says to ask the user to reproduce.
  Installed Chrome via playwright-core (scratchpad probe/verify.js): 13 of 46 iOS checks fail on the current code.
- [x] 2. Binary-search the cause. Form the candidate hypotheses, then rule them out until one survives. Confirm the surviving *mechanism* with runtime evidence before step 3.
  Wall: kick() caps every bounce at KICK=44 (touchpad push held at -44.0 for ~1s, harder push same -44).
  Overshoot: snap() eases with --spring-glide, which runs to 1.02 (drag release lands 1.5-1.7px past the edge).
  Snap too fast: 90% back in 113ms (iOS critically damped spring ~390ms); drag give() caps at MOST=120 (84px held where iOS gives ~125).
  Truncated arrival: trailing sub-pixel scroll events of a smooth-scrolled notch re-kick with size ~0 (arrival bounce 4.5px instead of ~18px).
- [x] 3. Plan the fix. If it crosses a function boundary, `architect` first. Delegate implementation to a subagent using your configured bug-fix model with a specific scope.
  Reference confirmed in source: super-ultra/ScrollMechanics SimpleScrollView.swift bounce uses Spring(mass: 1, stiffness: 100, dampingRatio: 1); RubberBand.swift coeff 0.55, dim = bounds size; threshold 0.5/scale; release velocity = gesture velocity, zero if stopped >= 0.1s.
  Delegated to poteto-agent (opus) with the spring brief; bar = verify.js exits 0.
  Focused-fix exception holds: cause is in one function (bounceAtEnds); no signature, ownership, CSS or caller change; verify.js reruns the failure on the original surface; iOS physics (rubber band c=0.55, critically damped spring) is the reference, no competing design. skip: architect.
- [x] 4. Verify on the same surface. The original repro now passes. "Inconclusive" or wrong-surface is not a pass. Flag it.
  Lead rerun of verify.js on the final file: 47 passed, 0 failed, exit 0. Diff confined to old lines 1133-1280; CRLF 1297/1297.
  Flag: CDP wheel steps jump in Chrome (headless and windowed), so smooth-scroll arrival is emulated in-page; real wheel and touchpad feel not driven.
  Checker kept at output/bounce/verify.js; curves at output/bounce/before-after.png.
  skip: /deslop and no-comments, there is no commit or review step in a workspace without git.
- [ ] 5. Stage the commits so the failing repro lands before the fix in git history.
  skip: the workspace is not a git repository.
- [ ] 6. Run **Opening a PR**.
  skip: the workspace is not a git repository and has no forge.

Follow-up 2026-12-20: the user found the snap-back "not quick and snappy". W raised from 16 to 28 in bounceAtEnds (KICK scales with W, so a notch still stretches ~33px).
  Notch settles in ~245ms (was ~445ms); drag release 90% back in ~145ms (was ~246ms). verify.js: the iOS timing check is replaced by 90% back in 0.1-0.2s and a notch back within 0.3s; build-up bar 1.3x -> 1.2x; "held" is read on the last frame before release. 49/49 pass, three runs.
Follow-up 2, 2026-12-20: "snap back faster! right after the mouse lets go". The return from rest on the critically damped spring eased in (7% the first frame). Now, once free content is not heading out, v = -W*x: exponential home from the first frame, no overshoot. Release no longer runs on outward (drag velocity tracking removed). A wheel step that finds the content heading home catches it (v = 0) before its kick.
  Drag release 90% back ~85ms (was ~145), 75% back by 50ms, settled ~200ms; notch settles ~180ms (was ~245). verify.js: new "over half way within 50ms" check, 90% back in 0.05-0.15s, five notches now really 60ms apart (wheelsEvery), build-up bar back at 1.3x. 51/51 pass, five runs.
Follow-up 3, 2026-12-21: "please remove the pulling snap animation from chat. it makes it a bit more laggy." Page bounce removed: elastic(page, #app) call, inside(), the page branches in elastic (now elastic(list)); CSS drops #app will-change and .chat-layout overflow-y: clip, keeps html overscroll-behavior-y: none so nothing bounces in the chat. Notice list bounce kept. verify.js: page scenarios now assert 0px bounce and #app will-change auto; 43/43 pass.
  Measured (headed Chrome, Intel UHD): removing the #app layer did not change the send-transition stalls (follow-up max gap 97-119ms before, 99-111ms after).
