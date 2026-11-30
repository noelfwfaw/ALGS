# Deploy

This directory holds the AlGS installer and the built-in updater.

## Installation

AlGS is distributed as a GitHub release archive or as a git checkout. Note that
neither the release archive nor the repository contains `toolkit/` (the pinned
Python 3.7.6, git and adb binaries). Copy `toolkit/` from an upstream
AzurLaneAutoScript installation before running `start_algs.bat`.

## Built-in updater

The updater is a **git** updater: it runs `git fetch` / `git log` and, when
applying an update, `git reset --hard origin/master`. Therefore it only works
if the install directory is a git checkout of
`https://github.com/noelfwfaw/ALGS` with a `.git/` directory.

- GitHub release archives have no `.git/`. `Updater.updater_available()` detects
  this and refuses to check or apply updates, so the archive is never rewritten
  by an accidental `git init` + `reset --hard`. Update by downloading the newest
  release and overwriting the files (keep `config/` and `toolkit/`).
- `AutoUpdate`, `CheckUpdateInterval` and `AutoRestartTime` default to
  `false` / `0` / `null`. To enable the scheduled updater on a git checkout, set
  them in `config/deploy.yaml` to `true` / `5` / `'03:50'`. The manual update
  button in the WebUI runs the update even while `AutoUpdate` is `false`.
- `GitOverCdn` defaults to `true`. Each release may ship an incremental git pack
  built by `dev_tools/build_git_over_cdn.py`; when a release has no pack (or the
  download fails) the updater falls back to the plain `git fetch`, so a missing
  asset never blocks an update. Set it to `false` to always use `git fetch`.
- All upstream ALAS / StarRailCopilot repository aliases and mirrors are
  redirected to AlGS in `DeployConfig.config_redirect()`.

The installer (`python -m deploy.installer`) still performs the initial
`git init` + fetch, but only against the AlGS repository.
