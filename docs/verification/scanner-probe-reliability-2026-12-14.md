# Scanner self-test reliability — 14 December 2026

Base revision: `f0614fc01ba7a37889d514337a20ac1ec274e886`, [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).

## Observed blocker

The [credential-scan job](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/49231443824/job/151456116812) failed in its self-test with `A new credential must be detected even in an exception path`. It failed before the complete Git-history scan. The other ten CI jobs and Dependency Review passed on that historical revision; this was not an all-green revision.

The test used arbitrary random hexadecimal strings. Gitleaks 8.30.1's [pinned default configuration](https://github.com/gitleaks/gitleaks/blob/v8.30.1/config/gitleaks.toml) applies entropy thresholds and built-in exclusions, including dictionary stopwords, to generic credentials. Random probes can fall outside the rule's accepted detection domain. The specific failing CI value was not retained, so its exact exclusion cannot be identified. A controlled excluded value reproduced the original assertion locally. Increasing alphabet diversity alone also failed during repeated testing, so entropy alone was not a sufficient repair.

## Change

`scripts/maintenance/check_secret_scan.py` now generates a fresh 52-character synthetic probe by interleaving a random permutation of the lowercase alphabet with a shuffled, balanced set of digits. The character distribution stays above 4.9 bits per character; alternating letters and digits avoids ordinary dictionary-word runs. These values are test inputs only and are never registered with a service or printed.

The check still scans each of the same five paths once per run, requires detection, and rejects any unredacted probe in its JSON report or console output. It still first verifies that the reviewed fictional values and source checksums are accepted. A failed assertion now includes only the relative path so future failures can be located without printing the generated value. There is no retry that accepts a missed probe.

**Scanner version, workflow, history-scan arguments, detection rules and exception configuration are unchanged.** No application code, role, account, Facilities access or running service was changed.

## Actual local results

- The new unit test passed: 25 generated probes checked for exact length, alternating character classes, balanced distribution and entropy above 4.9. One existing Starlette deprecation warning was emitted.
- **20 consecutive scanner self-tests passed using Gitleaks 8.30.1**: all 100 generated credential probes were detected and redacted, including in each existing exception path; reviewed fixtures were accepted in every run.
- Ruff checks and formatting passed for both changed Python files.
- These results do not certify the complete remote Git history. The replacement GitHub run must independently complete the self-test and history scan.

## Reproduce

From the repository root, with development dependencies and the verified Gitleaks 8.30.1 executable installed:

```powershell
python -m pytest tests/unit/test_secret_scan_fixture.py -q
python scripts/maintenance/check_secret_scan.py $gitleaksExecutable
```

The repeated local run invoked the second check 20 times with unchanged repository configuration, stopping on the first failure. Reports and probe files were temporary and were removed by the existing context manager. Full backend/frontend results from the base remain historical; they were not rerun solely for this fixture-generation change. Facilities access provisioning and the UI connection remain the next development work.
