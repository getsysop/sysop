# Security Policy

Sysop is client-side developer tooling — markdown skills, bash/python scripts, and git hooks that run locally inside your own repositories. There is no hosted service and no telemetry; the only outbound calls are ones you invoke explicitly (the `gh`-based skills, and whatever your own `checks.yml` commands do).

## Reporting a vulnerability

If you find a security issue — for example a script that can be made to execute untrusted input, a hook that leaks secrets into logs or command lines, or an injection path through task/config files — please report it privately rather than opening a public issue:

- **GitHub:** [private vulnerability reporting](https://github.com/getsysop/sysop/security/advisories/new) (the "Report a vulnerability" button on the Security tab), or
- **Email:** wade@cedarmountainsystems.com

Include the affected file or skill, a reproduction, and the impact you see. This project is maintained casually (see README § Support expectations), but genuine security reports are the exception I try to handle promptly.

## Supported versions

The default track is rolling `main` — both install paths follow the latest commit, and security fixes land there. On top of that, the intent is that reviewed checkpoints are cut as **tagged releases** (`vX.Y.Z`, with a GitHub Release and a `CHANGELOG.md` entry) — a tag marking a point that was reviewed and shipped.

**Current state, stated plainly:** **`v0.2.0` (2026-10-30) was the first release tag and `v0.2.13` (2026-12-26) is the latest of fourteen**, each on its day's public snapshot, with a GitHub Release and its `CHANGELOG.md` entry. Fourteen tags in fifty-eight days are not yet a cadence, so the cadence above is still the intent rather than the record. An earlier `v0.1.0` (2026-07-15) predated the `sysop/` vendor-directory migration — the installer refused it by design — and was deleted when the public history was reset to a single snapshot on 2026-10-28. `CHANGELOG.md` is dated per published snapshot. Between tags, **pin to a reviewed commit SHA** — `--ref` takes any rev, not only a tag (see below).

## How updates reach you — and how to pin

Sysop has no auto-update server: updates propagate because you (or your agent) pull the latest source. That also means a bad update — a compromised maintainer account, or a malicious merge — would reach you the same way. Pinning to a reviewed rev is the mitigation.

- **Bash-installer path** — by default it copies your local Sysop clone's **working tree**, not its HEAD (`bash sysop/scripts/sysop-update.sh` copies whatever is on disk in that clone, committed or not), while the lock records that clone's HEAD. A dirty clone therefore ships files that its recorded commit never contained; since Phase 306 the run warns and the lock carries `"source_dirty": true`. To install a committed tree, pin to a reviewed rev:
  ```bash
  bash install.sh <target> --packs <packs> --ref <tag-or-commit>   # fresh install, pinned
  bash sysop/scripts/sysop-update.sh --ref <tag-or-commit>               # update, pinned
  ```
  `--ref` takes **any rev your clone can resolve**. For *pinning*, that means a release tag or a commit SHA — a branch resolves too, but a branch moves, so it pins nothing. The release tags are listed above, and `CHANGELOG.md` dates each one; between tags, a commit SHA is the pin. **Take that SHA from the public repo (`getsysop/sysop`), never from a mirror or tester clone.** The public repository was deleted and recreated on 2026-10-29, so its history starts at that day's snapshot: any SHA taken from it before then, including the original launch snapshot and the `v0.1.0` tag commit, no longer exists there. Since then `main` appends normally, so take the SHA from current `main`. Mirror and tester repos are different in kind: they are *rebuilt* — force-pushed to a fresh root commit on **every** refresh — so a SHA taken from one of those is guaranteed to stop existing at the next one, and such a repo typically carries a single commit, making the SHA you already have the only one you could pin. The rev must exist in your clone (`git -C "$SYSOP_SRC" fetch --tags` for tags), and note that the update form resolves it against **`$SYSOP_SRC`** — an unset or stale `SYSOP_SRC` resolves the pin against the wrong clone. The lock records the pinned commit, so `--check` later shows how far behind HEAD you are. Omit `--ref` and you get the clone's working tree, as above — `--ref HEAD` is the cheap way to take its committed tree instead.
- **Claude Code plugin path** — tracks HEAD by commit SHA. The manifests deliberately omit a `version` field so plugin auto-update works per-commit (adding one would freeze updates until a manual bump, and Claude Code has no consumer-side "install `sysop@1.0.0`" pin). To hold a known state, disable auto-update for the Sysop marketplace (`/plugin` → Marketplaces → Sysop → Auto-update off) and update deliberately; for a hard pin, use the bash path at a `--ref` rev, and keep the plugin's auto-update off while it is pinned: `/review-close` stops at its first command whenever the plugin's skills and the installed `sysop/scripts/` come from different commits. A dedicated stable-channel marketplace may be added later if there's demand.

## Maintainer posture

The org account uses 2FA, and `main` is protected (a required test check runs on every PR). Convention/pack contributions land as **issues** the maintainer authors into the repo, never as auto-merged content — the curation rules that keep an open convention corpus safe to accept into are documented in [`CONTRIBUTING.md` § Contribution trust policy](CONTRIBUTING.md).

## Scope note

Sysop's skills instruct an AI agent; its deterministic floor (git hooks, `run_checks`, the validators) is the enforcement surface. A report that the **scripts or hooks execute or leak something they shouldn't** is a security report. A report that an *agent* can be talked past a prose instruction is expected behavior of the design (that's what the deterministic floor exists for) — file it as a regular issue if the floor should be extended to cover it.
