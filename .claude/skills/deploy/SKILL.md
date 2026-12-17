---
name: deploy
description: >-
  Use this skill when the user asks to deploy or install Award Tracker locally
  on this Windows or macOS machine ("/deploy", "deploy locally", "install the
  local build", "deploy exe/app"). Builds the local binary from the current
  checkout and copies it to the OS default installation location, with an
  optional auto-kill flag when Award Tracker is already running. Does NOT push
  branches, bump versions, tag, or publish GitHub releases — use /push or
  /release for those.
---

# /deploy — build and install locally on this machine

Build Award Tracker from the current checkout and install it into this
machine's default installation location so changes can be tested locally.

## Non-goals

This skill **must not**:

- modify `version.txt`, create commits, or push to `origin` (use `/push`)
- create git tags or GitHub releases (use `/release`)
- touch `%APPDATA%\AwardTracker` or `~/Library/Application Support/AwardTracker`
  user data (database, profiles, settings, logs)
- bypass OS elevation/UAC or write outside the workspace if access is refused

## Default installation locations

| OS | Default target | Script |
| --- | --- | --- |
| Windows | Existing Inno Setup install dir from registry (`AwardTracker_is1`), or `C:\Program Files (x86)\AwardTracker\awardtracker.exe` (`Program Files\AwardTracker` fallback) | `scripts/deploy-win.ps1` |
| macOS | `/Applications/AwardTracker.app` | `scripts/deploy-macos.sh` |

## Options

Parse any options the user included with `/deploy`:

- **Auto-kill** (`--auto-kill` / `-AutoKill` / "kill if running"): stop any
  running `awardtracker` process before building and replacing the installed
  binary. Without this option, the script refuses to overwrite a running app
  and asks the user to quit it or re-run with auto-kill.
- **Skip build** (`--skip-build` / `-SkipBuild`): deploy an already-built
  `dist/awardtracker.exe` or `dist/AwardTracker.app` without re-running
  PyInstaller.
- **Launch** (`--launch` / `-Launch`): start the newly deployed app after
  verifying the copy.
- **Custom target** (`--install-dir <path>` / `-InstallDir <path>`): install to
  a custom folder instead of the default location (for example
  `~/Applications` on macOS or a user-writable folder on Windows).

## Steps

### 1. Check whether Award Tracker is running

If the user did **not** ask for auto-kill, check first so you can either ask
before terminating a running app or let the script fail fast before spending
time compiling:

- **Windows**: `Get-Process -Name awardtracker -ErrorAction SilentlyContinue`
- **macOS**: `pgrep -f "AwardTracker\.app/Contents/MacOS/awardtracker" || pgrep -x awardtracker`

If it is running and the user did not opt into auto-kill, stop and ask whether
they want to re-run with auto-kill (or quit Award Tracker manually first).

### 2. Run the platform deploy script

**Windows** (PowerShell):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\deploy-win.ps1 [-AutoKill] [-SkipBuild] [-Launch] [-Elevate] [-InstallDir "<path>"]
```

- Pass `-AutoKill` only when the user asked to auto-kill running instances.
- Note on Windows permissions: `C:\Program Files (x86)\AwardTracker` requires
  Administrator rights. If the current shell is not elevated, `deploy-win.ps1`
  builds `dist\awardtracker.exe` first and then either:
  - triggers a standard Windows UAC prompt when `-Elevate` is passed in an
    interactive terminal, or
  - exits with the exact Administrator PowerShell command to copy the built
    binary into the install directory (never try to bypass UAC).

**macOS** (bash):

```bash
./scripts/deploy-macos.sh [--auto-kill] [--skip-build] [--launch] [--install-dir "<path>"]
```

- Pass `--auto-kill` only when the user asked to auto-kill running instances.
- Uses `ditto` to replace `/Applications/AwardTracker.app`, clears any
  `com.apple.quarantine` attribute on the local build, and verifies the
  deployed executable SHA-256 against `dist/AwardTracker.app`.
- If `/Applications` is not writable without `sudo`, report that and offer
  either `sudo ./scripts/deploy-macos.sh --skip-build ...` or
  `--install-dir ~/Applications`.

### 3. Report

Report:
- the checkout commit and embedded version (`build/awardtracker/version.txt`,
  resolved automatically by `packaging/awardtracker.spec` via
  `core.versioning.resolve_version`),
- whether any running process was stopped,
- the installed path and SHA-256 verification status (or the exact elevated
  command if Administrator/sudo permission was needed).
