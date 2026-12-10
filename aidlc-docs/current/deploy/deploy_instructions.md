# Deploy Instructions: Release Change Log

All steps are manual and run in the main checkout. The change is docs only: no restart, and switching branches is safe for the running platform, because no mounted file changes.

1. **Merge** the PR on GitHub.
2. **Update main**:
   - Execution: `git switch main && git pull`.
   - Validation: `git log -1` shows the merge.
3. **Check the 1.2 date**:
   - If the merge isn't on 2026-12-10, change the date in `CHANGELOG.md` (the 1.2 heading) and in `docs/evolution.md` (releases table, Phase 7), in a small follow-up PR, and do steps 4 and 5 after it merges. The anchors `#12-semantic-models-agents-and-bi-2026-12-10` change with the date, so update the links to them too, and run `scripts/verify/docs-links.py README.md docs CHANGELOG.md`.
4. **Create the release branch and tags**:

   ```sh
   git fetch origin
   git branch release-1.2 origin/main
   git tag -a v1.0 origin/release-1.0 -m "Release 1.0: Initial stack"
   git tag -a v1.1 origin/release-1.1 -m "Release 1.1: Observability enablement"
   git tag -a v1.2 origin/main -m "Release 1.2: Semantic models, agents and BI"
   git push origin release-1.2 v1.0 v1.1 v1.2
   ```

   - Validation: `git ls-remote --tags --heads origin | grep -E 'release-1|v1\.'` shows the three branches and three tags; the tags point at 9635342, 1508f03 and the merge commit.
   - Failure handling: a wrong tag can be removed with `git tag -d vX.Y && git push origin :refs/tags/vX.Y`, then created again.
5. **Optional**: create GitHub releases from the tags with the matching `CHANGELOG.md` section as the text.

Rollback: revert the PR. The branch and tags can be deleted as in step 4.
