# Contributing

Faultline is kept by one person. Issues and pull requests are welcome and are answered when time allows; a change may
be declined if it does not fit what the lab is for (breaking a QNX system on purpose and measuring whether it recovers
in time, with a verdict you can check).

## Before you start

- **A security problem is not an issue.** Follow [SECURITY.md](SECURITY.md).
- For anything larger than a small fix, open an issue first and say what you want to change and why.
- A wrong measurement or verdict is the most useful report. Give the campaign, the report (Markdown or HTML), the
  environment (QEMU or hardware, CPUs) and what you expected.
- Everyone taking part follows the [code of conduct](CODE_OF_CONDUCT.md).

## What you need

- **The host side** (the dashboard and the campaign runner in `dashboard/`, the tools in `tools/`): Python 3 with the
  standard library only, and bash. Their tests need nothing else.
- **The target side** (`target/`, `codelab/`): QNX SDP 8.0 and its `qcc`, and a QNX 8.0 target, as described under
  "Build and run" in the [README](README.md). These programs cannot be built or run without QNX.

## Check your change

```bash
python3 -m unittest discover -s tests -v     # the campaign runner and the dashboard server, with stand-in targets
python3 -m compileall -q dashboard tools codelab tests
for f in tools/*.sh; do bash -n "$f"; done
```

The same checks run in CI on every push and pull request ([`.github/workflows/host-checks.yml`](.github/workflows/host-checks.yml)),
and CodeQL analyses the Python, the workflows and the C code.

Optional coverage of the host code, with the `coverage` package installed:

```bash
coverage run --branch --source=dashboard -m unittest discover -s tests && coverage report -m
```

A change to `target/` must build with `tools/build-target.sh` without new warnings (`-Wall -Wextra`), and a change
that affects timing or recovery must be run against the pump campaign (`tools/dash.sh campaign pump`). Say in the pull
request which environment you ran it in, and attach the report.

## Tests

- New behaviour in the host code comes with a test for it, in the same pull request.
- A fix for a wrong verdict, measurement or report comes with a test that fails without the fix. The scripted target
  in [`tests/test_campaign.py`](tests/test_campaign.py) replays what fl-bridge reports for one step.
- A change to the target that changes a measured result updates the sample report or the README table with a new run,
  and says what changed.
- Tests are not removed or loosened to make a change pass.

## What a change must keep true

- **Numbers come from runs.** A figure in the README or a report is from a run whose report is kept, with its
  environment. Under QEMU, timings are approximate and are called that.
- **The checker is checked.** A campaign keeps at least one `expect_fail` step that must be caught.
- **The dashboard stays local by default.** It serves on 127.0.0.1 and refuses requests from other pages.

## Pull requests

- Small commits with a message that says what changed and why.
- By contributing you agree that your contribution is licensed under the [MIT licence](LICENSE).
