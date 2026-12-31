# The private browser

A student signs in to BUFS inside our page, and we never get the password. The real sign-in page runs in a browser in a Docker container on the server. The student sees a picture of it and types into it.

Three cards work this way: the student portal, e-Class, and the library. They can also work [with the student's own Chrome](#with-the-students-own-chrome). The timetable card has a session but no sign-in and no container.

```mermaid
flowchart LR
    subgraph student[Student's device]
        page[The page]
        frame["/portal/sign-in, an inner frame"]
    end
    subgraph host[Server]
        api["POST /api/portal"]
        session[Session in memory]
        bridge[Bridge of the card]
        viewer["WebSocket /api/portal/display"]
        subgraph container[Container for one student]
            worker[Worker]
            chromium[Chromium]
            x11[Picture of the screen]
        end
    end
    uni[University site]
    gemini[Gemini]
    page -->|commands| api --> session --> bridge
    bridge <-->|JSON lines| worker --> chromium
    frame <-->|picture, keys, clicks| viewer <-->|the same bytes| x11 --- chromium
    chromium -->|only the allowed addresses| uni
    bridge -.->|text with personal data hidden, not for the library| gemini
```

## A session

A session belongs to one browser and one card. It starts when the student opens a card. `app/core/sessions/connections.py` keeps all sessions in memory.

The tab that opened the card gets a secret, the `proof`. Every later command must bring it, so another tab cannot take over. If the same browser opens another card, the new session replaces the old one.

A session ends, and its container with it, when one of these happens:

- The student closes the card or leaves the page.
- Nobody uses it for 15 minutes.
- It is one hour old.
- The student does not begin within 180 seconds after opening a card.
- It has used all its turns.
- The browser in the container fails, or the university ends the sign-in.
- The server stops.

If the student does not finish the sign-in within 300 seconds, only the container ends. The card stays open, and the student can start the sign-in again. If the page is gone by then, the session ends too.

[Settings and limits](settings-and-limits.md#private-cards) names each limit. The container also stops itself after one hour, in case the server cannot do it.

## What the window may reach

Two things limit the browser in the container. The Chromium policy opens no page of a host that it does not name. The guard, code in the window, decides about each request, also those for pictures and data.

| Card | Hosts | What the guard lets through |
| --- | --- | --- |
| Student portal | `m.bufs.ac.kr`, `login.bufs.ac.kr` | During the sign-in, both hosts. Afterwards only reading on `m.bufs.ac.kr`. A press that loads a list may send one request back to its own page. While the student has a page to themselves, that page may send what the student sends. The print service of the portal is open for printed documents. |
| e-Class | `eclass.bufs.ac.kr`, `canvas.bufs.ac.kr` | Everything to `eclass.bufs.ac.kr`, where the sign-in is. To `canvas.bufs.ac.kr` only reading and the addresses that hand the sign-in over. |
| Library | `library.bufs.ac.kr` | Reading, except addresses that change something or lead to another service, and one POST, the sign-in. |

The policy also forbids file dialogs, saved passwords, printing, downloads, and extensions. For the student portal, `app/features/student_portal/container/hatch.py` passes files between a page and the student. [What the server receives](#what-the-server-receives) says when. In the windows of e-Class and the library, keys such as Ctrl, Alt, and F12 do nothing.

The container has a network, and Docker does not limit it. No option of `docker run` names the allowed hosts. The policy and the guard are the only limits.

The guard is asked about every request, but not again when the site answers a read with a redirect. This is known for e-Class and the library.

## How the picture reaches the page

1. The page shows `/portal/sign-in` in an inner frame. That page is `app/core/browser/display/index.html`.
2. The frame opens the WebSocket `/api/portal/display`. Its first message holds the `proof` and the current step, and must come within 6 seconds.
3. `app/core/browser/viewer.py` checks the cookie, the origin, the `proof`, and the stage of the card.
4. The server runs `socat` in the container with `docker exec`. This connects to the picture server, which listens only inside the container.
5. The server passes the bytes on in both directions. It does not read, change or save them.

A new viewer takes the place of the old one. The page draws the picture with noVNC. Nothing is copied from the container to the clipboard of the student.

The picture ends as soon as the sign-in is done, before the first page with the student's name is shown. For the portal it comes back when the student looks at a page or fills in a form. Keys and clicks then keep the session alive.

## What each card does after the sign-in

| Card | The browser | What happens | Gemini |
| --- | --- | --- | --- |
| Student portal | Stays open | The app moves through the approved pages, answers the question, or fills in a form. Only the student's own click sends a form. | Gets the text of the pages with personal data hidden |
| e-Class | Closes | The container keeps the sign-in and reads fixed addresses with GET. It reads all classes. If a question comes more than five minutes later, it reads them again first. | Sums up notices and answers questions, with personal data hidden |
| Library | Closes | The container reads fixed addresses with GET: loans, reservations, blocks, and study rooms. | Gets nothing |

e-Class never opens the attendance host `commons.bufs.ac.kr`. It asks for a file as a preview, so that the file does not count as viewed.

The details are on the pages [Student portal](../features/student-portal.md), [e-Class](../features/eclass.md) and [Library](../features/library.md).

## What the server receives

The server writes one JSON line for each command to the container, and gets one JSON line back. `app/core/browser/bridge.py` does this for all cards. A command has 25 seconds unless the card says otherwise. After that the container is closed.

| Card | Form of a reply | File |
| --- | --- | --- |
| Student portal | A status from a fixed list, or a page as lines of text with personal data hidden, its menus, its controls, and the addresses of public files | `app/features/student_portal/container/boundary.py` |
| e-Class | Classes, tasks, notices, posts, and lines of files, each with fixed fields | `app/features/eclass/container/shapes.py` |
| Library | Loans, reservations, blocks, and rooms. There is no field for a name, a student number, or a barcode. | `app/features/library/container/shapes.py` |

The shape is checked in the container and again on the server. An unknown reply ends the session. An error in the container is told as a code and never as its text, because that text could hold an address with private data. The cookie of the sign-in never leaves the container.

Files of a portal form take a line of their own, the WebSocket `/api/portal/files`. It is open only while the student has the page, or when a lookup ended on a printed document. The server keeps none of them. `app/features/student_portal/container/hatch.py` holds the limits.

## The images

`start.bat` builds four images. The build folder is always `app/`.

| Image | Built on | Files from `app/` | Dockerfile |
| --- | --- | --- | --- |
| `bufs-portal` | Python | `app/features/student_portal/container/`, `app/core/sessions/failures.py`, `app/core/personal_data.py` | `infrastructure/docker/student_portal/Dockerfile` |
| `bufs-browser` | Python | `app/core/browser/container/` | `infrastructure/docker/browser/Dockerfile` |
| `bufs-eclass` | `bufs-browser` | `app/features/eclass/container/` | `infrastructure/docker/eclass/Dockerfile` |
| `bufs-library` | `bufs-browser` | `app/features/library/container/` | `infrastructure/docker/library/Dockerfile` |

`bufs-browser` never runs alone. The student portal does not build on it. It has a window and a key handler of its own, because it needs a larger screen, Korean typing, and forms.

Beside each Dockerfile, `Dockerfile.dockerignore` shuts everything out and then names what may come in. Keys and saved chats cannot enter an image.

**The folders in the image have the same names as in the project.** `app/features/eclass/container/` becomes `/srv/app/features/eclass/container/`. The same `import` line then works on the server, in the tests, and in the container. It also shows at once which file of the project a line in the image comes from.

A file in a `container/` folder may import only what its image holds. `tests/architecture/test_containers.py` checks that, and that the tags are the same everywhere. [Change a container](../how-to/change-a-container.md) has the steps.

## How a container is started

`app/core/browser/bridge.py` starts it. The server never builds or downloads an image.

| Option | Why |
| --- | --- |
| `--rm`, `--name bufs-signin-<id>` | The container is removed when it ends, and the server can stop it by name. |
| `--pull=never` | A missing image is an error, not a download. |
| `--interactive`, `--init` | Commands come through the input. Ended child processes are cleaned up. |
| `--read-only`, `--tmpfs /tmp` | Nothing can be written except in memory, up to 320 MB. Files there cannot be run. |
| `--memory=1g`, `--memory-swap=1g`, `--shm-size=256m`, `--pids-limit=400` | One student cannot use up the server. |
| `--cap-drop=ALL`, `--cap-add=SYS_CHROOT` | No rights except the one that the sandbox of Chromium needs. |
| `--security-opt=no-new-privileges` | A process cannot gain rights. |
| `--security-opt seccomp=…` | Only the system calls in `infrastructure/docker/seccomp.json` |
| `--log-driver=none`, `--ulimit core=0` | No log and no memory dump on the disk |
| `--env LANGUAGE=ko` | The language of the browser's own messages. The student portal takes it from the student's page. e-Class and the library always use Korean. |

There is no published port and no folder of the server inside. The processes run as the user `portal`, not as root.

## Which rule protects what

| What is protected | Rule | File |
| --- | --- | --- |
| The session of one student | Cookie, `proof`, origin, and time limits | `app/core/sessions/connections.py`, `app/core/sessions/api.py` |
| The picture and the keys | Only the tab with the `proof`, only in the right stage, one viewer | `app/core/browser/viewer.py` |
| The server | The options above | `app/core/browser/bridge.py`, `infrastructure/docker/seccomp.json` |
| Other sites | The list of hosts | `app/features/student_portal/container/policy.json`, `app/features/eclass/container/policy.json`, `app/features/library/container/policy.json` |
| Records at the university, during the sign-in | The guard of the window | `app/features/eclass/container/window.py`, `app/features/library/container/window.py`, `app/features/student_portal/container/live.py` |
| Records at the university, after the sign-in | A fixed list of addresses, read with GET | `ADDRESSES` in `app/features/eclass/container/site.py` and `app/features/library/container/site.py` |
| Portal pages that the AI may not read or change | The access setting of each page | `app/features/student_portal/container/catalog.py`, `app/features/student_portal/container/window.py` |
| Names, numbers, and contact details | They are hidden before the text leaves for Gemini. | `app/core/personal_data.py`, `app/features/eclass/hiding.py`, `app/features/eclass/container/own.py` |
| The server against a strange reply | Fixed shapes | The files in [What the server receives](#what-the-server-receives) |

Students still have to trust the people who run the server. The keys pass through it, although the code does not look at them. [Student portal privacy](../features/student-portal-privacy.md) lists what must be tested before a trial with real records.

## With the student's own Chrome

With `--own-chrome`, no card uses a container. The student signs in in a window of their own Chrome, and our extension stands between that Chrome and the server. For e-Class and the library it reads one address at a time. For the student portal it [lends the server the window](#a-window-for-the-student-portal).

```mermaid
flowchart LR
    api["POST /api/portal"] --> session[Session in memory] --> reader["Bridge of the card,<br>with its reader"]
    reader <-->|one address, one reply| line["WebSocket /api/portal/own-chrome"] <--> page[The page] <--> extension[Our extension]
    extension -->|GET with the sign-in of this Chrome| uni[University site]
```

1. The server asks through the extension whether the student is signed in. That takes the session and the token of the site. If one is missing, the extension opens the real sign-in page in a small window. It closes the window when the answer is yes.
2. The reader of the card runs in the server and asks for one address after the other. `app/core/browser/own_chrome.py` sends each one to the page, and the page hands it to the extension.
3. The extension looks for the address in its list, sends the request, and brings the reply. The page passes it on in pieces and keeps nothing.

The session, its time limits and its `proof` are the same as with a container. If the line of the page breaks, the page opens it again, and the server repeats what has no reply yet.

| What is protected | Rule | File |
| --- | --- | --- |
| The sign-in | The student types the password into the page of the university. The cookie and the token stay in the extension. | `app/extension/worker.js` |
| Records at the university | Only GET, and only for the addresses of the two cards. The extension follows no redirect. | `app/extension/addresses.js` |
| The extension | Only our own page can ask. Other sites and other extensions cannot. | `app/extension/manifest.json` |
| The line | Cookie, origin, and `proof` | `app/core/browser/own_chrome.py` |
| The server against a large or strange reply | The reader runs in a thread of its own. All open replies of a visit have one limit, and a page of text has a smaller one. | `app/core/browser/own_chrome.py` |
| A student against the next one at the same computer | After each reading e-Class says who is signed in. If it is somebody else, the visit ends. | `app/features/eclass/bridge.py` |

Here the whole replies reach the memory of the server, because the reader runs there. Before a text goes to Gemini, the same code hides the same data.

### A window for the student portal

Gemini needs the page of the portal itself. So the extension lends one window of the student's Chrome for one visit.

```mermaid
flowchart LR
    card[Bridge of the card] <-->|the usual commands| reader["Reader, a program<br>beside the server"]
    reader <-->|protocol of the developer tools| line["WebSocket /api/portal/own-chrome"] <--> page[The page] <--> extension[Our extension]
    extension <--> window[The lent window] --> uni[m.bufs.ac.kr]
```

1. The extension opens the portal in a new window, and the student signs in there. The server only hears whether the page has a button to sign out.
2. When it has one, the server starts the reader, `app/features/student_portal/own_chrome.py`. It is the reader of the container with another way to its browser.
3. The reader works in the window, in a tab beside the first one. Our page passes on what the two say to each other. Each side counts its messages and keeps them until they have arrived, so a line that breaks loses nothing.
4. When a form is ready, the window comes to the front, and the student has the page to themselves. Everything works there as in any other window. Then the student gives it back in the card.
5. When the visit ends, the window closes. A page that the student has to themselves stays open.

| What is protected | Rule | File |
| --- | --- | --- |
| The sign-in | The window is lent after the sign-in and only while it shows the portal. A tab that goes to the sign-in page is given back before that page is there. No command can ask for a cookie, and no message carries one. | `app/extension/lend.js` |
| Everything else in this Chrome | Only the window that the extension opened is lent. The list `COMMANDS` says what the reader may ask of it. | `app/extension/lend.js` |
| Records at the university | While the server has the window, it loads only the portal. A request that could change something is held back, and so is every file. Rules in Chrome itself block what leaves too fast for our code. | `app/extension/lend.js` |
| The server against made-up messages | Only the kinds in `EVENTS` go on to the reader, and none of them can name a file on the server. | `app/core/browser/lent_window.py` |
| The memory of the server | The reader has a limit, and only so many run at once. | `app/features/student_portal/bridge.py` |

The bar at the top of Chrome, which says that the extension is debugging this browser, stays as long as the window is lent. **Cancel** in it ends the visit. [The decision](../decisions/lent-chrome-window.md) says what this way costs.

[Let students sign in with their own Chrome](../how-to/sign-in-with-own-chrome.md) says how to try it.

## With made-up data

With `--portal-demo` no card uses Docker. e-Class and the library answer from made-up data in the server. The student portal runs its real worker with a local browser on pages that are part of the project. [Run it on this computer](../how-to/run-locally.md) says how to start it.
