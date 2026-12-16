# Faultline 0.1.0

The first tagged version of Faultline, a fault injection and recovery lab for QNX 8.0. It gives a version number to
what the `master` branch already did, adds tests and CI for the parts that run without QNX, and closes one hole in the
dashboard.

Faultline crashes, freezes and starves processes of a running QNX system on purpose, slows their replies and corrupts
their readings, and measures how fast each failure is noticed, how fast the process is running again, whether the
100 Hz control loop kept its 5 ms deadline, and whether the pump stayed within its limits. It writes a pass or fail
report.

## Run it

You need QNX SDP 8.0 with an activated licence (free for non-commercial use through QNX Everywhere), Linux or WSL2 for
the QEMU target, and Python 3. The full steps are under "Build and run" in the
[README](https://github.com/zuhairhalawa/faultline/blob/v0.1.0/README.md):

```sh
git clone --branch v0.1.0 https://github.com/zuhairhalawa/faultline.git && cd faultline
tools/build-target.sh && tools/make-vm.sh && tools/vm.sh start && tools/vm.sh deploy && tools/vm.sh run
tools/dash.sh start && tools/dash.sh campaign pump
```

Without QNX you can still read the code, the sample report and the codelab, and run the host tests:
`python3 -m unittest discover -s tests`.

## What the pump campaign showed

One run in QEMU with KVM and 4 virtual CPUs, from
[docs/sample-report.md](https://github.com/zuhairhalawa/faultline/blob/v0.1.0/docs/sample-report.md): 9 of 9 steps as
required, including the last step, which must break the deadline and was caught. The two design problems that runs
like this exposed in the pump (a frozen server holding its client despite a timeout, and crash detection waiting for
core dumps) are described in the README with their fixes. Timings in QEMU are approximate.

## New in this version

- **Security:** the dashboard refuses fault and campaign requests from other web pages and requests that name a host
  it was not started for. Use `--allow-host` with `--bind` if you open it by another name.
- 29 host tests with scripted targets, CI that runs them, CodeQL (Python, workflows, and the C code without a build),
  OpenSSF Scorecard and Dependabot.
- `SECURITY.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `CITATION.cff` and a changelog.

## Before you rely on it

- The pump is a simulation used to show recovery behaviour. It is not a medical device and makes no clinical claims.
- fl-bridge accepts fault commands on TCP port 7700 without authentication. Use Faultline on a lab VM or an isolated
  network ([SECURITY.md](https://github.com/zuhairhalawa/faultline/blob/v0.1.0/SECURITY.md)).
- The target programs have no automated tests, and the aarch64 build has not been tested.
- Faultline was written in November 2026 and is kept by one person.

## Reporting problems

Wrong verdicts, measurements and requests: <https://github.com/zuhairhalawa/faultline/issues>. Suspected
vulnerabilities: privately, as described in
[SECURITY.md](https://github.com/zuhairhalawa/faultline/blob/v0.1.0/SECURITY.md).
