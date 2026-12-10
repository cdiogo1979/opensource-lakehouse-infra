# Integration Test Instructions: Release Change Log (fact check)

1. **Release placement**: every intent linked under a release in `CHANGELOG.md` is in the first branch whose `aidlc-docs/archive/` contains it (`origin/release-1.0`, `origin/release-1.1`, otherwise main).
2. **Coverage**: every archived intent is linked in `docs/evolution.md`. Every intent since the 1.0 stack is in `CHANGELOG.md`, or left out on purpose with the reason recorded.
3. **Upgrade notes**: compare each release's notes with `git diff` of `.env.example`, the `lakehouse.sh` commands and the Compose services, networks and volumes between the release branches, and with the intents' deploy documents (`release-facts.md`).
4. **Spot checks**: claims in the change log against the reference pages (retention, intervals, counts).
5. **Rendering**: read `CHANGELOG.md`, `README.md` (the diagram) and `docs/evolution.md` on GitHub after the push.
