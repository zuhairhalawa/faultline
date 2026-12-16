# Security policy

## Reporting a vulnerability

Please report a suspected vulnerability **privately**, through GitHub:

1. Open <https://github.com/zuhairhalawa/faultline/security/advisories/new> (the **Security** tab, then
   **Report a vulnerability**) and describe the problem.
2. If GitHub does not offer you that form, open an ordinary issue that says only "I would like to report a security
   problem privately", with no details. The maintainer will open a private advisory and invite you to it.

There is no email address for security reports. Do not put the details in a public issue, discussion or pull request.

A useful report has: what you found, the commit or version, the steps or the file that shows it, and what an attacker
gains. Faultline is kept by one person on a best-effort basis: reports are acknowledged when the maintainer can, with
no guaranteed response time and no bounty. Please allow time for a fix before you publish details.

## Supported versions

| Version | Supported |
|---|---|
| The latest release, and `master` | Yes |
| Anything older | No: update first |

## What Faultline is, and what that means for security

Faultline breaks a system on purpose. It is a lab for a QNX virtual machine or a test board, not something to run on
a network you do not control, and the pump it ships with is a simulation, not a medical device.

- **The dashboard** (`dashboard/server.py`) can inject faults. It serves on 127.0.0.1 unless you pass `--bind`, it
  refuses requests that name a host it was not started for, and it refuses fault and campaign requests sent by
  another web page. It has no login.
- **fl-bridge** on the target listens on TCP port 7700 on every interface of the target, with no authentication, and
  passes fault commands to `/dev/faultline/inject`. That is by design for a lab VM on QEMU's host-only bridge.
  Anyone who can reach port 7700 on a target can inject faults into it, so keep a real board on an isolated network.
- `tools/make-vm.sh` gives the VM root login by SSH key, and creates `~/.ssh/id_ed25519` without a passphrase if you
  have none (the README says so).

## What counts

- A way for a web page, another user of the host or a file to make the dashboard inject a fault, start a campaign,
  read a file outside `reports/` or run code, other than the documented `--bind` and `--allow-host` choices.
- Text from a campaign file, a report or the target that runs as script in the dashboard or in an HTML report.
- A crash, hang or memory error in a target program caused by input from outside its documented interface, for
  example a malformed command line written to `/dev/faultline/inject` or sent to fl-bridge.
- A problem in this repository's own workflows.

## What does not count

- That fl-bridge and the target accept fault commands without authentication on the lab network (described above).
- The faults Faultline injects on purpose, and what the pump does under them. A wrong verdict or measurement is a
  bug: open a normal issue.
- Vulnerabilities in QNX, QEMU, libvirt or the QNX SDP. Report those to their vendors.
- Anything that needs control of your machine, your browser or the VM first.
