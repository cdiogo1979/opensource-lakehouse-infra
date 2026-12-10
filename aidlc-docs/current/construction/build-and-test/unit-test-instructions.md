# Unit Test Instructions: Release Change Log

1. Links and anchors: `python3 scripts/verify/docs-links.py README.md docs CHANGELOG.md`. Expected before closure: only the links to `aidlc-docs/archive/20261210-release-changelog/intent-summary.md` fail (closure creates it). After closure: none.
2. Host suite (some tests read docs and the workflow files): `python3 -m pytest -q tests --ignore=tests/jupyterhub`.
3. Secrets: search the diff for keys, tokens and passwords (only the published `ChangeM3!` may appear).
