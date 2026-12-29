# What stands before accounts

29 December 2026. In force.

## Situation

The owner wants students to sign in with their Google accounts later. No user name and no password will be saved here. Three gaps had to close first.

- **Cost.** A limit existed for one question and none for a day. One student could ask all day.
- **Privacy.** Nothing told a student what is saved and who receives it. The text of a deleted chat stayed readable in the database file.
- **Private sign-ins.** One hash of the cookie named both the browser and the student. With accounts, an e-Class session that somebody opened on a computer of the library would also have been open on that student's phone.

## Decision

1. **The browser and the student are two things.** `browser` in `app/core/web_policy.py` names the device, `owner` names the student. A private sign-in and its two WebSockets belong to the browser. Chats, the profile, the amount of the day and the invitation belong to the student. Today both functions return the same hash. Accounts will change only `owner`.
2. **A day has an amount in dollars**, one for each student and one for everybody together. [The amount for one day](../features/research-reliability.md#the-amount-for-one-day) describes it.
3. **One invitation code can close the door** for a first trial. [Account](../features/account.md#the-invitation-code) describes it.
4. **One button deletes everything**, and a privacy page says what that is.

## Reasons

These were the other choices.

- **Count questions instead of dollars.** A number of questions is easier to explain to a student. But it does not limit the bill. Six [measured questions](research-team.md) cost between 0.10 and 0.24 dollars each, and cards and notice labels cost money without being a question.
- **A list of invited e-mail addresses.** Somebody must prove that an address is theirs. That proof is the account, so the list can only come with it.
- **An invitation without a table**, as a cookie made from the code. Then anybody could try codes with that cookie as fast as they like, and the limit on wrong codes would not see it.
- **A limit on wrong codes for each address.** Behind a proxy all requests come from one address. The real one stands in a header, and the app would have to know which proxy to believe.
- **A list to which each feature adds its own deleting.** The order matters. An open card reads the chat and the profile, so it ends first. The file is written last. Five lines in `app/main.py` show that order.
- **Google sign-in at once.** For an app that people really use, Google asks for a [public home page with a privacy policy](https://developers.google.com/identity/protocols/oauth2/policies). So this work comes first in any case.

## What it costs

- A student who deletes the cookie begins with a new amount. Only the amount for everybody stops them.
- When the amount for everybody is used up, nobody can ask until midnight. One person with many browsers can cause that.
- Somebody who sends 20 wrong codes a minute keeps new students outside. Those who are in notice nothing.
- The database clears the place of deleted text, so deleting writes more than before. Deleting 120 MB of saved pictures took between 1 and 4 seconds on the owner's computer, and every other request waits that long. All students together can have 128 MB of them.
- The privacy page repeats in words what the code does. A person must keep the two equal.

## What accounts still have to bring

- `owner` must look the account up each time. Then a request that is on its way while an account is deleted finds nobody to save for. Today the mark for the browser does this.
- Deleting everything must end the private sign-ins on every device of the student. Today it ends the one in the browser that asks, because a student is one browser.
- Another account in the same browser must end the private sign-in there. A session does not know which student opened it.
- The chats and the profile of a browser must move into the account, or the page must say that they stay behind.

## What would make us change it

- **Accounts.** Then the amount belongs to a person, and a list of invited people becomes possible.
- **A trial in which many students reach their amount.** Measure first what their questions cost, then choose other amounts.
