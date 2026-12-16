# Changelog

Notable changes to Faultline, newest first. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and the version numbers follow [Semantic Versioning](https://semver.org/). A measured figure belongs to the run that
produced it, not to a version: a report records its own environment.

## [0.1.0]

The first version with a number. It names what the `master` branch already did, adds tests and checks for the parts
that can run without QNX, and closes one hole in the dashboard. Its date is the date of the `v0.1.0` tag. Longer notes:
[docs/release-notes-v0.1.0.md](docs/release-notes-v0.1.0.md).

### What it contains

- **The target** (C, QNX SDP 8.0): a supervisor that starts, watches and restarts processes; a simulated infusion pump
  made of a plant model, a motor driver (resource manager), a flow sensor (message passing with deferred replies) and
  a 100 Hz controller; a fault injector at `/dev/faultline/inject` (crash, hang, CPU flood, slow replies, stuck
  readings); and fl-bridge, which streams state and events to the host on TCP port 7700.
- **The host** (Python standard library): a dashboard with the live flow trace and fault buttons, and a campaign runner
  that injects the faults of `campaigns/pump.json` in order, judges each against its limits, and writes a Markdown and
  HTML report.
- **Tools** to build the target, make and run a QEMU image, deploy, and run campaigns from the shell.
- **The codelab** "Why your QNX TimerTimeout doesn't time out", with its client and server.

### Security

- The dashboard now refuses a fault or campaign request sent by another web page, and any request that names a host
  it was not started for (for example a DNS name rebound to 127.0.0.1). Before, a page from any site open in the same
  browser could send the same request as the dashboard's own page and inject a fault. `--allow-host` adds a name when
  the dashboard is served with `--bind`.

### Added

- 39 tests of the campaign runner and the dashboard server that run without QNX, with scripted targets.
- CI on every push and pull request: those tests, and checks that the Python compiles, the shell scripts parse and the
  campaign files are valid JSON. CodeQL for the Python, the workflows and the C code (without a build). OpenSSF
  Scorecard and Dependabot for the pinned actions.
- `SECURITY.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `CITATION.cff`, this changelog and release steps
  ([docs/RELEASING.md](docs/RELEASING.md)).

### Not in this version

- No prebuilt target programs or VM image. Building needs QNX SDP 8.0 with a licence (free for non-commercial use
  through QNX Everywhere), as the README describes.
- The target programs have no automated tests; they are checked by running the pump campaign on a QNX target.
- The aarch64 (Raspberry Pi) build has not been tested.

[0.1.0]: https://github.com/zuhairhalawa/faultline/releases/tag/v0.1.0
