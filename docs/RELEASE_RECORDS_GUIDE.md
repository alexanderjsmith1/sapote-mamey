# Read release and validation records

Use these records to identify the archive you received and see which tests were recorded for it.

**Which version do I have?** Open the first lines of [RELEASE_MANIFEST](../RELEASE_MANIFEST.md). They give the bundle version, the engine version and the build stamp. The `bundle_version` in [`pyproject.toml`](../pyproject.toml) is the authority if the two ever differ.

**Was it tested?** The manifest summarizes tests recorded at the cut. Check the build stamp as well as the version. The source-tree and extracted-archive suites can have different counts and flags. Use the selected seal receipt and the logs it identifies to tell them apart. A candidate built by applying patches to an earlier archive can still carry that archive's manifest and test counts, and those counts say nothing about the candidate's bytes. The manifest also does not cover files you edited later. To test your own copy, see [CONTRIBUTING](../CONTRIBUTING.md).

## Where each record lives

| Record | What it tells you | What it does not tell you |
|---|---|---|
| [RELEASE_MANIFEST](../RELEASE_MANIFEST.md) | Version, engine, build stamp, recorded test results | That your edited copy passes, or that a separate seal exists |
| [CHANGELOG](../CHANGELOG.md) | What the maintainers changed, version by version | That every listed version was released |
| [RELEASES_LOG](../RELEASES_LOG.md) | A partial table of logged releases | That an archive was built from a row |
| [CONTRIBUTING](../CONTRIBUTING.md) | How to run the tests and send a change | That the default test run covers every partition |
| [SECURITY](../SECURITY.md) | How to report a security problem | That a private reporting channel is active |
| [Bootstrap file audit](BOOTSTRAP_FILE_AUDIT.md) | Which assistant instruction files exist and what each does | That every assistant finds them on its own |
| [ENGINE_LINEAGE](ENGINE_LINEAGE.md) | History of engine behavior | That new outputs can be pooled with old ones |

A file title, a changelog line or a PASS row in a record does not authorize a release.

## Check an archive you received

1. Open [RELEASE_MANIFEST](../RELEASE_MANIFEST.md). Note the version and the artifact status line.
2. Use the seal receipt selected for that build. It may have a versioned filename. Compare the archive's filename, byte count and SHA-256 with the receipt. Record whether they match.
3. Use `SOURCE_CHECKSUMS_SHA256.txt` to compare listed files in an extracted copy with their recorded hashes. This checks the listed files in the copy. Keep the archive and its separate receipt for archive identity.
4. Check the source-tree and extracted-archive outcomes separately. If the logs are unavailable, report the recorded results as receipt claims and say that you could not verify them from the logs. If the seal receipt is unavailable, report that archive identity could not be checked against it.
5. When you edit the extracted tree, keep the original manifest and seal receipt as historical evidence. Test the edited copy before presenting its results.

## Generated files

Do not hand-edit generated content. The Bootstrap file audit is generated from `bootstrap_contract.yml`. The test totals in the manifest are written by `tools/gen_release_manifest.py`. Cut mechanics, including its `--fixed-point` mode, are in [CUT_PROTOCOL](../CUT_PROTOCOL.md). `python tools/sync_version.py --check` reports whether the version anchors agree; a missing lineage file gives a warning, not a failure.
