# Send animation: words fly into the bubble (Bug fix playbook)

Goal: when the student hits send, the words travel from the composer into their bubble smoothly, iOS-like. The user said "also fix the chat bubble animation when the user hit send" without naming the symptom.

- [x] 1. Reproduce it yourself on the matching surface via the driver skill (Non-negotiables), even when a debug or instrumentation protocol says to ask the user to reproduce.
  Probe: scratchpad send/probe.js, Playwright on installed Chrome, message API faked (no agent run). Follow-up and first-question sends.
  Seen: ~100-150ms frame stalls at the start of the flight (Intel UHD, real GPU); a ghost of the old composer melting upward in a follow-up while the real composer stays; flight starts ~250ms after Enter with an instant fake API.
  Mid-task the user asked not to have visible Chrome windows; probes are headless with GPU flags from here.
- [ ] 2. Binary-search the cause. Form the candidate hypotheses, then rule them out until one survives. Confirm the surviving *mechanism* with runtime evidence before step 3.
  Refuted: landing jump from the smooth scroll in paintTurns (Chrome tracks the live bubble; group lands at 561 = bubble top 561).
  Refuted: #app will-change layer from the page bounce (stalls unchanged after removal).
  Main-thread scripts are not it: long animation frames are render time, update callback 37ms, no long scripts after ready.
  Bisect (headless Chrome on the Intel GPU, 3 runs each): one 130-290ms freeze right after send in every variant, novt included (no view transition: 128-246ms follow-up, 50-234ms first). The freeze is the new page state's first draw, not the animation. Still open.
  Separate cause, confirmed: the 8px blur in dock-melt/dock-form. Removing only those two blurs: follow-up 36-68 frames vs base 10-19; first 48-63 vs 35-46; later hitches gone.
- [x] 3a. Fix the blur: playground.css dock-melt/dock-form are fades only.
  Verified on the served file: follow-up 66-67 frames per flight (was 10-19), first 39-78 (was 35-46), no script errors. Freeze still 129-303ms.
  Open: the first-draw freeze; the ghost composer in a follow-up (old form snapshot morphs into the wait card while the real form stays). Asked the user which symptom they meant.
- [ ] 3. Plan the fix. If it crosses a function boundary, `architect` first. Delegate implementation to a subagent using your configured bug-fix model with a specific scope.
- [ ] 4. Verify on the same surface. The original repro now passes.
- [ ] 5. Stage the commits so the failing repro lands before the fix in git history.
  skip: the workspace is not a git repository.
- [ ] 6. Run **Opening a PR**.
  skip: the workspace is not a git repository and has no forge.
