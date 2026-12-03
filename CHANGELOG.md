# Project history

## 3 December 2026 — Public-snapshot fixes

- Removed the row-level SQLite database and the generated test summary from the public snapshot; `.gitignore` now blocks `*.sqlite` and `*.db` everywhere.
- `test_results_consistency` now skips when the row-level clean CSV is absent, so a fresh clone passes (135 tests, 12 skipped without the raw data).
- CI compile step now checks `src tools tests` (it pointed at folders that no longer exist).
- README rewritten: per-finding caveats, pilot-sizing warning, verification status and quick start for a checkout without the raw data.

## 3 December 2026 — Repository organization and publication readiness

- Replaced opaque SQL query filenames with names describing the business question.
- Standardized deliverable filenames for direct use in GitHub and portfolio links.
- Consolidated the latest engineering review into `docs/implementation_review.md`.
- Removed superseded audit notes and the standalone release-version marker.
- Updated documentation and code references to match the current repository structure.
- Kept analytical outputs and source data unchanged; this cleanup is organizational, not a new statistical analysis.

## Earlier project work

The project history is represented by the current implementation, methodology, tests, and generated evidence. Older version-specific audit snapshots have been removed to avoid presenting obsolete states as current.
