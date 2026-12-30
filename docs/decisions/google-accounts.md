# Students sign in with Google

30 December 2026. In force.

## Situation

The owner wants accounts and wants to keep no user name and no password. Until now a student was a browser. Somebody who deleted the cookie lost the chats and began the day with a new amount. The same student had other chats on the phone than on the computer.

[What stands before accounts](before-accounts.md) had prepared the amounts for one day, the privacy page and the button that deletes everything. Its last part lists what was still missing. This decision brings it.

## Decision

1. **Google says who a student is.** The server learns the number of the Google account and nothing else. It keeps a scrambled form of that number.
2. **Only what belongs to one student needs the sign-in.** These are the questions, the chats, the profile and the private cards. The notices, the calendar and the privacy page stay open to everybody.
3. **Two settings switch the accounts on.** Without them every browser is a student of its own, as before. So nobody has to sign in on the owner's own computer.
4. **The page asks for the sign-in when it is needed.** A student who sends a question signs in, comes back, and the question goes out by itself.
5. **A sign-in belongs to one browser and lasts 90 days.** Signing out ends it there. Deleting everything ends it on every device.
6. **What a browser had before moves into the account.** If the account has a profile already, that one stays.

## Reasons

These were the other choices.

- **Passwords of our own.** The owner does not want to keep any. A lost password also needs a way to get a new one, and that needs an address.
- **The Microsoft account that BUFS gives its students.** It would show who studies at BUFS, and a Google account does not. The owner chose Google because it is easier to manage. We have not asked what the university would have to allow.
- **Asking for the email address too.** It would help the owner to find the chats of a student who writes to them. But then a stolen database would name the students.
- **A sign-in before the first page.** It is simpler to build. But the notices and dates are public, and a student should see what the app does before they sign in anywhere.
- **A list of invited students, or a code.** The owner does not want one.
- **The button that a script of Google draws.** The page loads no script from another site, and that should stay so. We draw the button by [Google's rules](https://developers.google.com/identity/branding-guidelines). Only its font is our own.
- **A library for the sign-in.** The server sends one request and reads one answer. `httpx` and Pydantic do that, and both were here. Google itself says that [the signature needs no check](https://developers.google.com/identity/openid-connect/openid-connect) if the answer comes straight from Google over HTTPS.
- **The hash of the number as the name of the owner, without a word in front.** The hash of a cookie names a browser, and a cookie can hold any text. So somebody could have sent the number of another student as a cookie and read their chats. The word `google:` in front makes the two different.

## What it costs

- A student without a Google account cannot ask.
- Google knows when a student signs in here.
- Anybody with a Google account can sign in. A person with several accounts has several amounts for the day. The amount for everybody still limits the bill.
- Google refuses its sign-in inside other apps, such as KakaoTalk. The page recognises such a browser by the name that it sends, and says how to leave it. In an app that sends another name the hint is missing.
- The form of the number is scrambled and not secret. Whoever has both the database and the Google number of a student can find that student's chats.
- The secret of the app is in `.env` beside the other keys. The Python of the browser agent runs under the same account and could read that file. [Host the service](../how-to/host.md#before-you-invite-students) says so for all keys.
- A second page of settings, at Google, now belongs to the project.
- Anybody can come back from Google with an invented code as often as they like. Each time the server asks Google once and refuses. Nothing limits this yet.

## What would make us change it

- **Strangers use up the amount of the day.** Then the sign-in must show who studies at BUFS, and the Microsoft account is the first thing to look at.
- **Many students open the page from KakaoTalk and give up.** Then a second way to sign in is worth its work.
