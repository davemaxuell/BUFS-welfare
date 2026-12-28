"""Who is signed in to a university site. One session per browser, with a secret that only its tab holds.

`api` is the one address for the commands of every sign-in card, and `connections` decides who may go on. `visit` is the base
for a card's steps, `wire` for its commands. `failures` holds the only reasons that a container may report.

One thing here knows a card. `THEIRS` in `visit` names two steps of the student portal.
"""
