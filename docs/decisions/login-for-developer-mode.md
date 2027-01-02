# A login for developer mode only

2 January 2027. In force.

## Situation

The [trial on Railway](railway-trial.md) stood behind one shared password. Nobody could open the page without it. The owner now wants more and more students to try the app. A password that every student needs is soon known to everybody, and it turns away those who only want to have a look.

The password was the first limit on what strangers can cost. Since then the server has got others: [an amount for each day](before-accounts.md), [a block after three refusals](misuse-block.md) and [accounts](google-accounts.md), which wait for two settings.

The owner also has to try the app without these limits. **Developer mode** was hidden on hosted servers, so the owner used up the same amount as a student there.

## Decision

- **Everybody who knows the address can open the site and ask.**
- **The username and the password now belong to developer mode.** The switch in the settings asks for them. The two names in the environment stay, so nothing has to change in Railway.
- **While it is on, no limit of the day holds.** These are the amount for one student, the amount for everybody, the limits for roadmaps and a block. What limits a single answer stays: its time, its steps, one running question for each student, and the queue.
- **The server keeps who has it on.** It belongs to the student, so to the Google account or, without accounts, to the browser. It ends with the switch, after 30 days, and for everybody when the username or the password changes.
- **Its cost is added up apart.** It takes nothing from the amount for everybody, so a long test does not close the app for students.
- **Thirty wrong logins within ten minutes close the login for ten minutes**, for everybody.

[Developer mode](../features/account.md#developer-mode) describes how it works today.

## Reasons

These were the other choices.

- **Give the password to all students.** Then it would also open developer mode for all of them.
- **Ask for the password in the page alone.** Everybody can change what stands in their own browser. So the server decides who may ask without a limit.
- **A new name for the password in the environment.** `BUFS_STAGING_PASSWORD` no longer says what it is for. But with a new name the owner would have to change the settings of the running service at the same moment as the code.
- **The login window of the browser.** It was there before. We cannot choose its words, it sends the password along with every later request, and nobody can sign out of it.
- **A list of Google accounts in place of a password.** Nobody would have to type anything. But the trial has no accounts yet. And the app knows no email addresses, so the owner would first have to find out the number of an account.
- **Count wrong logins for each browser or each address.** A new browser costs nothing. Behind a proxy all visitors can seem to have one address. So the count is one for all.
- **Ask for the login again after each visit.** The owner tries the app every day. Thirty days are short enough that a forgotten browser does not stay open for ever.

**The trace is not locked.** With developer mode the page shows steps, tokens and cost. The server gives these for a question to the student who asked it, and the page needs a part of them while every student waits. They show nobody else's question. So the login protects the money and not the view.

## What it costs

- **Strangers can use up the day.** The address is enough to ask. Without accounts, whoever deletes the cookie begins with a new amount. So one person can use up the 5 dollars of everybody, which is about thirty questions. Then all students wait until midnight.
- **Whoever knows the password can spend without a limit of ours.** It has to be long and random. Only a limit for the month at Google stops them.
- **Somebody can keep the login closed** by guessing all the time. Students notice nothing of it, and whoever has developer mode on keeps it.
- **The server answers one question at a time on Railway**, and eight can wait. That was chosen for fewer than fifteen students who come at different times. Nobody has measured how it feels with more.

## What would make us change it

- Everybody signs in with Google. Then a list of accounts can replace the password.
- Several people need developer mode. Then each of them should have a login of their own.
- The amount for everybody is often used up before the evening.
