'use strict';

/** What to say for each status of the server, in Korean and in English. */
const TROUBLE = {
  401: ['이 브라우저에서 쿠키를 켠 뒤 이 페이지를 다시 열어 주세요.', 'Turn on cookies in this browser, then open this page again.'],
  403: ['코드가 맞지 않아요. 받은 코드를 다시 확인해 주세요.', 'That code isn’t right. Please check the one you were given.'],
  429: ['틀린 코드가 너무 많이 들어왔어요. 1분 뒤에 다시 넣어 주세요.', 'There were too many wrong codes. Please try again in a minute.'],
};
const NO_ANSWER = ['연결하지 못했어요. 잠시 뒤에 다시 눌러 주세요.', 'Couldn’t connect. Please try again in a moment.'];

const door = document.querySelector('#door');
const code = document.querySelector('#code');
const start = door.querySelector('button');

function explain([korean, english]) {
  const lines = [[korean, 'ko'], [english, 'en']].map(([text, lang]) => Object.assign(document.createElement('p'), { textContent: text, lang }));
  document.querySelector('#door-note').replaceChildren(...lines);
}

door.addEventListener('submit', async (event) => {
  event.preventDefault();
  start.disabled = true;
  try {
    const response = await fetch('/api/invitation', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ code: code.value }),
    });
    // The address stays the same, so a link to a question opens that question now.
    if (response.ok) return location.reload();
    explain(TROUBLE[response.status] ?? NO_ANSWER);
  } catch {
    explain(NO_ANSWER);
  }
  start.disabled = false;
  code.select();
});
