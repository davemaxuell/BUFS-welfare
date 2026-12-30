# Let students sign in with their own Chrome

With the option `--own-chrome`, e-Class and the library need no Docker. The student signs in in a window of their own Chrome, and the extension in `app/extension/` reads for the server. [The decision](../decisions/own-chrome-extension.md) says why. The student portal is not part of it.

**Nobody has used this version with a real account yet.** The tests use a made-up e-Class and a made-up library. They run at the address of the trial on Railway and behind its password, but on this computer.

## Try it on this computer

1. Open `chrome://extensions` in Chrome.
2. Switch on **Developer mode**.
3. Click **Load unpacked** and choose the folder `app/extension`. **BUFS 학생 도우미** appears in the list.
4. Stop the server if it runs. Then start it with the option.

   ```sh
   uv run python -m app.main --own-chrome --open
   ```

5. Ask about your classes or your loans, and press the button for the sign-in. A small window opens.
6. Sign in there. The window closes by itself, and the card shows what it has read.

This is a **real sign-in**, and e-Class asks Gemini, which is **paid**.

| What you see | What to do |
| --- | --- |
| The card asks for the extension | Check that it is switched on, and reload the page. The address must begin with `http://127.0.0.1:7861`. The extension answers neither `localhost` nor another port. |
| The window stays open after the sign-in | Press **Show the window again** in the card. If nothing changes, cancel the sign-in and start again. |
| No window opens, and the card shows your records | This Chrome was signed in already. |
| A part of the card is missing | The site did not answer, or the extension does not know the address. See the next section. |
| e-Class could not give a file | Open the file on e-Class. If e-Class hands a file on to another server, the extension cannot follow. |
| The card says that you are signed out | Somebody has signed out of e-Class or the library in this Chrome, or has signed in with another account. |

## Change an address

The extension refuses every address that is not in its list.

1. Change `ADDRESSES` in `site.py` of the card, and [raise the tag of its image](change-a-container.md#raise-a-tag).
2. Write the list of the extension.

   ```sh
   uv run python -m scripts.extension_addresses
   ```

3. Raise `version` in `app/extension/manifest.json`.
4. Press the round arrow of the extension at `chrome://extensions`.

A student gets the new version only after the Chrome Web Store has checked it. Until then a new address stays a gap in their card.

## Add a card

1. Add the site to `SITES` in `app/extension/worker.js` and to `host_permissions` in `app/extension/manifest.json`.
2. Add its list in `scripts/extension_addresses.py`.
3. Write a class with `OwnChrome` in `bridge.py` of the card. `OwnChromeLibrary` in `app/features/library/bridge.py` is the shortest example.
4. Choose that class in `build_app` in `app/main.py` when `own_chrome` is on.

## Publish it

Only the owner can do this. It needs a Google account, a fee that is paid once, and the consent to the rules of the store. The facts here are from [Google's pages](https://developer.chrome.com/docs/webstore/register), read on 30 December 2026. Nobody has gone through these steps for this extension yet.

1. Register as a developer of the Chrome Web Store.
2. Copy the folder `app/extension`. In the copy, take `http://127.0.0.1:7861/*` out of `externally_connectable` in the manifest, so that no program on a student's computer can ask. Take out `key` too, because the store makes its own.
3. Pack the copy as a zip file and upload it. Do not publish it yet.
4. Copy the [public key](https://developer.chrome.com/docs/extensions/reference/manifest/key) from the tab **Package** to `key` in `app/extension/manifest.json`. Copy the number of the item to `EXTENSION` in `app/frontend/components/sign_in/own-chrome.js`. `tests/architecture/test_extension.py` compares the two.
5. Give the address of the privacy page, `/privacy`, and say what each permission is for. `cookies` is for the token that both sites want beside the cookie. `storage` remembers the sign-in window.
6. Choose who can find it. **Unlisted** lets everybody install it who has the link. **Private** is for named testers.
7. Send it in. Google says that a check mostly takes a few days and can take a few weeks. The permission for cookies can make it longer.

The store also wants a public sentence that says that the extension follows [its rules for the data of users](https://developer.chrome.com/docs/webstore/program-policies/limited-use).

## Use it on Railway

The trial starts with `--sample-records --own-chrome`. The student portal shows its sample rows, and e-Class and the library are real.

1. Put the extension into your Chrome with the first three steps of [Try it on this computer](#try-it-on-this-computer).
2. Open the address of the trial in this Chrome, and sign in to the trial.
3. Ask about your classes or your loans, and press the button for the sign-in. The rest is the same as on this computer.

**Every tester needs the extension.** Until it is in the Chrome Web Store, give them the folder `app/extension` as a zip file. They unpack it and load it in the same way. Without the extension, the two cards only say that it is needed.

No site of BUFS answers that server. The course plans and the documents of lessons come from public sites of the university without the extension, so the e-Class card has to do without them there.

To switch it off, take `--own-chrome` out of `infrastructure/docker/railway/start.sh` and [put the trial up again](railway.md#upload-only-after-approval). The two cards then show made-up students.

[The decision about the trial](../decisions/railway-trial.md) says what this means for the records of the testers.
