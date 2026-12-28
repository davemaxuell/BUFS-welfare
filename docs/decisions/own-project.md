# The project owns its environment

29 December 2026. In force.

## Situation

The service uses the package browser-use for its browser agent and for its connection to Gemini. Until December 2026 there was a checkout of browser-use beside the service, and the service ran in the environment of that checkout. Packages that only the service needed were added to the `pyproject.toml` of the other project.

This had three effects. Nobody could install the service without that changed checkout. Some packages that the service imports came only because another package brought them. The keys stood in the `.env` of the checkout.

The checkout had no changes in its source code. Only its `pyproject.toml` and its lock file differed.

## Decision

- `pyproject.toml` names every package that the app imports, and `uv.lock` fixes all versions.
- browser-use is a dependency from Git at commit `68dd14f0b5203a086dac0f50acee6b3322e4bd7f`. This is 16 commits after version 1.0.12.
- `.env` stands in the project folder. `app/config.py` says where.
- The old checkout stays as a separate project in [third_party](../../third_party/README.md). It is not in Git, and the app does not need it.

## Reasons

The commit contains the recovery from the Gemini error "too many requests", HTTP 429. Version 1.0.12 on PyPI does not have it. A branch can change from one day to the next. A commit cannot.

These were the other choices.

- **Keep the checkout as the environment.** Every installation would depend on local changes that no history of this project shows.
- **Copy browser-use into this project.** We would then own all of its code and have to merge each new version by hand.
- **Use the released version.** It lacks the recovery that the service needs.

`uv.lock` takes only packages that were published before the day in `exclude-newer`. One package has a later day of its own. A new version therefore arrives only when somebody moves that day.

## What it costs

- Git must be installed, and the first `uv sync` needs the network.
- Nothing gets newer by itself, security fixes included. An upgrade is a step that somebody plans, tests and measures. [third_party](../../third_party/README.md#take-a-new-version-of-browser-use) lists the steps.
- Playwright is named in `pyproject.toml` for the tests and in two `requirements.txt` files for the images. The versions must stay equal.

## What would make us change it

A released version of browser-use contains the recovery. Then the line for the Git source can go, and Git is not needed for the installation any more.
