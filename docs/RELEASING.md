# Releasing Faultline

A release is a Git tag `vX.Y.Z` on `master` and a GitHub release made from it. No binaries are attached: the target
programs are built by each user with their own QNX SDP.

## 1. Check

On a machine with QNX SDP 8.0 and the QEMU target:

```sh
tools/build-target.sh                 # no new warnings
tools/vm.sh start && tools/vm.sh deploy && tools/vm.sh run
tools/dash.sh start && tools/dash.sh campaign pump    # every step as required; keep the report
python3 -m unittest discover -s tests
```

If the numbers in the README or `docs/sample-report.md` are to change, replace them with the new run's report in the
same pull request and say which environment it ran in.

## 2. Prepare the release commit (through a pull request)

1. Set `version` in `CITATION.cff`, write the entry in `CHANGELOG.md` and the notes in `docs/release-notes-vX.Y.Z.md`.
   Links in the notes are absolute (`https://github.com/zuhairhalawa/faultline/blob/vX.Y.Z/...`), because the notes
   become the body of the GitHub release.
2. Merge, and wait for the `host checks` and `codeql` workflows to pass on `master`.

## 3. Archive on Zenodo (once, before the first release that should get a DOI)

Zenodo archives only the releases made after the repository is switched on there. Sign in at <https://zenodo.org> with
GitHub, open **GitHub** in the account menu, press **Sync now** and switch `zuhairhalawa/faultline` on.

## 4. Tag and release

```sh
git switch master && git pull --ff-only
git tag -a v0.1.0 -m "Faultline 0.1.0"        # -s instead of -a signs the tag, if you have a signing key
git push origin v0.1.0
gh release create v0.1.0 --title "Faultline 0.1.0" --notes-file docs/release-notes-v0.1.0.md --verify-tag
```

## 5. After the release

If Zenodo archived it, add the DOI to `CITATION.cff` and a DOI badge to the README in the next pull request.
