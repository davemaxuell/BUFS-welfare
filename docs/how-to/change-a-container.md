# Change a container

Private sign-ins run in Docker containers. The server starts one container for each student and destroys it afterwards. An image has a tag, such as the 4 in `bufs-eclass:4`. **When a file inside an image changes, raise its tag.** The server never builds an image, so without a new tag it can go on with the old one and nobody notices. [The private browser](../architecture/private-browser.md#the-images) describes the images.

## Which files are in which image

| Image | Files | Used by | Its folder |
| --- | --- | --- | --- |
| `bufs-portal` | `app/features/student_portal/container/`, `app/core/sessions/failures.py`, `app/core/personal_data.py` | The student portal card | `infrastructure/docker/student_portal/` |
| `bufs-browser` | `app/core/browser/container/` | The base of the next two. It never runs alone. | `infrastructure/docker/browser/` |
| `bufs-eclass` | All of `bufs-browser`, and `app/features/eclass/container/` | The e-Class card | `infrastructure/docker/eclass/` |
| `bufs-library` | All of `bufs-browser`, and `app/features/library/container/` | The library card | `infrastructure/docker/library/` |

The folder of an image holds its `Dockerfile` and a `Dockerfile.dockerignore`, which names what may be copied. Everything else stays out, so keys and saved chats can never enter an image. A change of the `Dockerfile` needs a new tag too.

The server uses some of the same Python files. After a change, restart it as well, so that both sides have the same version.

Not everything that a card needs is in an image. `app/core/browser/bridge.py`, `app/core/browser/display/` and `infrastructure/docker/seccomp.json` belong to the server. They need a restart and no new tag.

## Raise a tag

1. Find your file in the table above.
2. Raise the number everywhere it stands. To find each place, search the project for the name of the image, for example with `git grep "bufs-portal:"`. Leave `docs/archive/` and `CHANGELOG.md` as they are.

   | Image | Places |
   | --- | --- |
   | `bufs-portal` | `app/features/student_portal/bridge.py`, `start.bat`, the first line of `infrastructure/docker/student_portal/Dockerfile`, this page, [Start of the server](../architecture/startup.md) |
   | `bufs-browser` | `start.bat`, the comment at the top of `infrastructure/docker/browser/Dockerfile`, the `FROM` line of the e-Class and the library `Dockerfile`, this page, [Add a sign-in card](add-a-sign-in-card.md), [Start of the server](../architecture/startup.md). Then raise `bufs-eclass` and `bufs-library` too. |
   | `bufs-eclass` | `app/features/eclass/bridge.py`, `start.bat`, the first line of `infrastructure/docker/eclass/Dockerfile`, this page, [Start of the server](../architecture/startup.md) |
   | `bufs-library` | `app/features/library/bridge.py`, `start.bat`, the first line of `infrastructure/docker/library/Dockerfile`, this page, [Start of the server](../architecture/startup.md) |

3. If you added a file, check that `Dockerfile` and `Dockerfile.dockerignore` let it in.
4. If you want another version of Playwright, change it in `pyproject.toml` and in both `requirements.txt` files, in `app/features/student_portal/container/` and `app/core/browser/container/`. The three must be equal. Then run `uv lock`, and raise all four tags.
5. Run `uv run pytest tests/architecture`. It is free, needs no Docker, and compares the tags and the files.

## Build the images

Run these commands in the project folder, in this order. `bufs-browser` comes before the two that build on it. On Windows, `start.bat` runs the same commands.

```sh
docker build --tag bufs-portal:12 --file infrastructure/docker/student_portal/Dockerfile app
docker build --tag bufs-browser:1 --file infrastructure/docker/browser/Dockerfile app
docker build --tag bufs-eclass:4 --file infrastructure/docker/eclass/Dockerfile app
docker build --tag bufs-library:3 --file infrastructure/docker/library/Dockerfile app
```

A build is free and downloads the browser the first time.

## Test the real images

```sh
uv run pytest -rs -m docker tests/integration
```

The containers of these tests have no network. Two earlier mistakes showed only inside the real image, so do not leave this step out. `-rs` lists each skipped test with its reason. A skipped test means that Docker does not run or that the image was not built. e-Class has no such test.

## Remove old images

`docker image ls` shows them. Keep the last tag until the new one has run for a while. To go back, change the tag back in the same places.
