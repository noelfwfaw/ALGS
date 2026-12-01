# Deploy

This directory holds the AlGS installer and the built-in updater.

## Installation

AlGS is distributed as a GitHub release archive or as a git checkout. Note that
neither the release archive nor the repository contains `toolkit/` (the pinned
Python 3.7.6, git and adb binaries). Copy `toolkit/` from an upstream
AzurLaneAutoScript installation before running `start_algs.bat`.

## Built-in updater

The updater is a **git** updater: it runs `git fetch` / `git log` and, when
applying an update, `git reset --hard origin/master`. It follows the latest
commit of `master`, so a fix reaches installs without a new release or tag.

- A `git clone` of `https://github.com/noelfwfaw/ALGS` updates directly.
- The full release package (`AlGS-<tag>-full.zip`) has no `.git/` but ships
  `.algs-version`. Its first update runs `git init` + `fetch origin master` +
  `reset --hard origin/master`, converting the folder in place; tracked code
  is replaced and `.gitignore`d files (`config/` user configs, `toolkit/`, `log/`,
  `screenshots/`) are kept. Later updates are plain `git pull`.
- A GitHub "Source code (zip)" has neither `.git/` nor `.algs-version`.
  `Updater.updater_available()` keeps the destructive conversion off for it, so
  it must be replaced manually.
- `AutoUpdate`, `CheckUpdateInterval` and `AutoRestartTime` default to
  `true` / `0` / `null`: update once at startup, then only when triggered. Set
  `CheckUpdateInterval` to a minute count for periodic checks and
  `AutoRestartTime` to a daily restart time. The manual update button in the
  WebUI runs the update even while `AutoUpdate` is `false`.
- `GitOverCdn` defaults to `true`. Each release ships a git pack built by
  `dev_tools/build_git_over_cdn.py` with the objects up to that tag; a checkout
  applies it first and then still runs `git fetch origin master`, because a
  release never contains the latest commits. When the pack is missing or fails,
  only the fetch runs. Set it to `false` to skip the pack. A release package has
  no `.git/` yet, so its first update downloads the history with that fetch.
- All upstream ALAS / StarRailCopilot repository aliases and mirrors are
  redirected to AlGS in `DeployConfig.config_redirect()`.

The installer (`python -m deploy.installer`) still performs the initial
`git init` + fetch, but only against the AlGS repository.
