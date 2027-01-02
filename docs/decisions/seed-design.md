# The look follows SEED Design

2 January 2027. In force.

## Situation

The owner wanted every screen of the page to look finished, and all of them alike. The owner chose the [foundations of SEED Design](https://seed-design.io/foundations), the public design system of Karrot (당근).

The page had grown part by part. Each part was good when it came, but together they no longer matched.

- Colours and sizes had names, but many rules wrote their own. There were 39 text styles, 36 shadows, and 17 widths at which the layout changed.
- Each feature drew its own buttons, rows and labels.
- Some grey words were too pale for SEED's rule, most of all in the menu and in dark mode.
- A list showed one line of text while it loaded. After a failure, some lists offered no way on.
- Days and hours were written in three ways.

## Decision

1. **One file holds every value**, `app/frontend/styles/tokens.css`. The names and most of the values are SEED's.
2. **One set of parts** draws every button, label, card, field and window. It stands in `app/frontend/styles/app.css`.
3. **Gold is for the next step.** White and grey take the place of the cream. At most one button in a view is gold, and the words on it are dark.
4. **Phones and Macs show their own font.** Other computers load Pretendard. NanumSquareRound is no longer used. Answers grow from 15 to 16 px.
5. **The layout changes at three widths of SEED's.** Below 768 px an open section of the menu fills the screen.
6. **Every list can load, be empty and fail.** Each time it shows what is so and what the student can do.
7. **There is one way to write a day and an hour**, and one friendly tone in both languages.
8. **Decoration comes to rest.** The campus drawing stirs for two seconds.
9. **A test keeps all this.** `tests/architecture/test_styles.py` refuses a value that is written out.

[Styles](../architecture/frontend.md#styles) says how to use it.

## Reasons

| What | Before | After |
| --- | --- | --- |
| Rules in the style sheets | 2,710 | 1,963 |
| Colours written out beside the names | 34 | 10, for the button of Google and the lit windows of the drawing |
| Text styles | 39 | 29 |
| Shadows | 36 | 16 |
| Widths at which the layout changes | 17 | 3 |
| Fonts that a phone or a Mac loads | 503 KB | none |
| Fonts that another computer loads | 503 KB | 806 KB |
| First visit on a computer, until a student can write | 0.55 s | 0.56 s |
| The next visit | 0.28 s | 0.29 s |
| First visit on a phone that is four times slower | 1.06 s | 0.89 s |
| The next visit | 0.66 s | 0.62 s |

The times are the middle of three rounds on the owner's computer. Each answer of the server came 150 ms late, as from one far away.

These were the other choices.

- **SEED's React packages.** The whole page would need [a build step](page-without-a-build-step.md). We took the values, the icons and the rules, and draw the parts ourselves.
- **A new style sheet on top of the old ones.** It would have been quicker. But then each part has two looks, and the next change has to find both.
- **Keeping the old look and only tidying it.** The pale words and the missing states would have stayed.
- **Karrot's orange.** It is the mark of another company, and BUFS has its gold.
- **Gold for words and lines too.** Gold on white is too pale to read.
- **Pretendard on phones too.** The letters would be the same everywhere. But a phone would wait for 806 KB, and its own font is as good.
- **SEED's colours for the kinds of dates in the [calendar](../features/academic-calendar.md).** Any two kinds can meet on one day. Some pairs look alike to people who do not see red or green well. So we measured eight of our own.
- **A drawing that goes on moving.** SEED advises against animations of two seconds or more, because they draw the eye away from the words.

## What it costs

- Students who know the page find it changed from one day to the next. Everything stands where it stood, except the sections of the menu on a phone.
- A computer with Windows loads 0.3 MB more on its first visit. After that the browser keeps the fonts.
- The sign-in window shows a picture of a page of the university, and those pages are always light. So its own words stand on white in the dark theme too.
- One strip keeps its old dark green. The private browser of the student portal lays it over a page that has opened another window. A new colour there needs a new image, so it can wait for the next one.
- The letters of a phone differ a little from those of a Windows computer, so a line can break in another place. Our pictures come from Windows.
- SEED goes on without us. We have its values of January 2027, and nothing brings newer ones.
- **No student and no real phone has tried it yet.** The tests and the pictures come from Chrome on the owner's computer.

## What would make us change it

- BUFS gets rules of its own for how its services look.
- Students no longer find something that they found before, most of all in the menu on a phone.
- The page gets a build step for another reason. Then SEED's own parts are worth another look.
