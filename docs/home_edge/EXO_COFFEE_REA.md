# EXO Coffee REA research receipt

Status: `BLOCKED_REA` (source audit completed; REA was not executed)

Date: 2026-12-15 UTC. Repository base: `alanua/Skeleton` commit
`20f83462b4619bbb3e9fe68387ffffc234cad407`, tree
`27cabfad7e17d4a8ce987ebd2d0154ad675671f5`.

## Decision

There is no canonical, executable REA route from this worktree to DE-PC or HP.
No REA command was run, no APK was submitted to REA, and no REA report was
produced. The exact blocker is the absence of all three items needed to make
that claim truthfully:

1. a reviewed Skeleton adapter whose target identity is DE-PC or HP and whose
   allowlisted operation launches REA against a digest-bound artifact;
2. a current node enrollment/attestation and private transport configuration
   for that target; and
3. an authenticated REA execution receipt containing the tool version,
   command, input SHA-256, output SHA-256, exit status, and collection time.

The assigned source-only runner also cannot reach GitHub through the shell:
`git ls-remote https://github.com/adrian-2414745/coffee-log.git ...` returned
`Could not resolve host: github.com`. The authorized web reader could inspect
public indexed records, but it is not a DE-PC/HP execution route and cannot
stand in for REA.

## Canonical route audit

The following sources were read from Git objects already present in the
Skeleton checkout.

| Source | Exact revision | What it establishes | What it does not establish |
|---|---|---|---|
| `docs/android/HOME_MEDIA_REGRESSION_GUARD.md` from #4939 | `b51de7f63e5a338e7dd174ffbab401228be81b64` (tree `3805472fdab12dcf38bfb392e9b3564a18d5ae2f`) | Historical DE-PC/WSL inventory named REA 6.8.0, Ghidra 12.1.4, diffoscope 336, Androguard 4.1.4, and JADX 1.5.6. The guard consumes sanitized reports. | Current availability, a remote command, a target enrollment, or an authenticated REA run. The document explicitly says the wrapper does not run tools. |
| #5073 pre-publication acceptance | `ca17b80e04050a4e4bcc65722364c6ed6dd65d8e` (tree `d30b1e20040ebf6b795a5c3ec8b8d14bbc43b64b`) | Requires five artifact-bound comparison reports named `git`, `diffoscope`, `jadx`, `androguard`, and `rea`; rejects absent, failed, or mismatched reports. | A producer for any report. `core/home_prepublication_acceptance.py` is an admission gate only. |
| `docs/HOME_EDGE_EXECUTOR.md` and `core/home_edge/executor.py` | base commit above | A signed one-shot OpenSSH executor exists with a `read_only` lane. | Authority to redirect that route to DE-PC or HP. `DEFAULT_NODE_ID` is exactly `home-edge-01`; request validation rejects other node IDs. |
| `core/home_edge/remote_windows_audit.py` | base commit above | A bounded PowerShell system-inventory operation exists. | A general Windows command route or REA adapter. `TARGET_NODE = DEFAULT_NODE_ID`; its script inventories OS/hardware/security only. |

Consequently, #4939 and #5073 define report semantics and fail-closed
acceptance, not an REA workflow. The generic executor is not authority to
invent a new target or send issue-controlled shell. Running `npx`, installing
REA, adding a raw SSH command, or treating the web reader as REA would violate
the task boundary.

## Evidence and hashes

Commands were run from the assigned worktree only:

```text
$ git --version
git version 2.43.0
$ python3 --version
Python 3.12.3
$ sha256sum --version | head -1
sha256sum (GNU coreutils) 9.4
$ git rev-parse HEAD
20f83462b4619bbb3e9fe68387ffffc234cad407
```

SHA-256 is over the bytes emitted by `git show REV:PATH` (not the Git blob
object header):

| Evidence artifact | SHA-256 |
|---|---|
| #4939 `docs/android/HOME_MEDIA_REGRESSION_GUARD.md` | `43c29274de18f02a31a4b3a7d24c016f9a63622c4e8fc3a35b81721c85f4c869` |
| #5073 `docs/android/HOME_PREPUBLICATION_ACCEPTANCE.md` | `abd70511620b07fefb6f586a9afe82a17052a60dccc4bd45e2ee8cd5b51a0257` |
| base `core/home_edge/remote_windows_audit.py` | `1db6fea32a0683f7409779320f8bc9e92b2a9aebd0e4995827957a37293745bb` |
| base `docs/HOME_EDGE_EXECUTOR.md` | `e69642fff7c8d4f9bc71b4c53581b516ef7d10b9ded53b3c287cd9ff7aaf7f8c` |

The public comparative reference selected for the source audit is Coffee Log
v1.1.0, repository `adrian-2414745/coffee-log`, GPL-3.0-only, package
`io.github.adrian2414745.coffeelog`. F-Droid's public build log pins the build
to commit `15e80efeab4f0722336756f1f8a6e9fb158c6139`, records Gradle 8.11.1 and
`assembleRelease`, and reports a successful source-to-reference-binary
comparison. The published APK SHA-256 is
`c5f2ce6caabb17969eaec6ef569c73a79b2584349a09aa6ec0783a41d9f0cc15`.
These are public provenance facts, not a local download or REA result.

Reproduce the Skeleton evidence hashes with:

```bash
git show b51de7f6:docs/android/HOME_MEDIA_REGRESSION_GUARD.md | sha256sum
git show ca17b80e:docs/android/HOME_PREPUBLICATION_ACCEPTANCE.md | sha256sum
git show 20f83462:core/home_edge/remote_windows_audit.py | sha256sum
git show 20f83462:docs/HOME_EDGE_EXECUTOR.md | sha256sum
```

## Required unblocker

A future REA task must first add or identify a reviewed typed adapter bound to
one enrolled DE-PC/HP node. Its request must contain immutable upstream commit
and APK SHA-256 values, select `read_only`, forbid install/update/network
fallback, and write private raw output outside the public repository. Its
public receipt must contain only node identity hash, REA version, canonical
command identifier (not arbitrary shell), input hashes, report hashes, exit
status, timestamps, and redacted findings. Only a successful authenticated
receipt may change this status from `BLOCKED_REA`.
