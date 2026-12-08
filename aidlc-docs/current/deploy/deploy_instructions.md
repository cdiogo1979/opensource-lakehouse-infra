# Deploy Instructions: LibreChat data agent

Every step is manual and runs on the platform host, from the repository root.

1. **Merge.**
   - Prerequisites: PR #19 merged, then this PR approved and merged.
   - Execution: merge on GitHub. Then, with the platform stopped (`scripts/lakehouse.sh stop`), `git switch main && git pull` in the main checkout. Don't switch branches while it runs: the single-file mounts break.
   - Validation: `git log -1` shows the merge.
2. **Anthropic key** (required input).
   - Execution: put the key in `.runtime/credentials/anthropic-api-key` with mode 0600. Already in place on this machine.
   - Validation: `start-librechat` doesn't stop with "Anthropic API key missing" (exit 2).
3. **Python for the setup scripts.** The `python3` first on `PATH` must have PyYAML. Use the same one `scripts/lakehouse.sh start` already needs.
4. **Start the platform.**
   - Execution: `scripts/lakehouse.sh start`. This creates the StarRocks OAuth2 client secret, restarts the FE with the `oauth2_*` settings, and creates the agent logins.
   - Validation: "StarRocks is ready"; `scripts/lakehouse.sh reconcile-starrocks --dry-run` plans no agent-login changes.
   - Failure handling: if the FE doesn't come up healthy, remove `.runtime/container-mounts/starrocks-oauth2-client-secret` and start again. The FE then starts without OAuth2, and the agent can't query.
5. **Start the module.**
   - Execution: `scripts/lakehouse.sh start-librechat`.
   - Validation: "LibreChat is ready at http://127.0.0.1:3080"; `librechat-status` shows all six services healthy; the LibreChat log shows `[MCP] Initialized with 2 configured servers` and no "Domain ... is not allowed".
6. **Smoke test.**
   - Execution: sign in at http://127.0.0.1:3080, ask a tpch question, and follow the StarRocks sign-in link once.
   - Validation: an answer with SQL; the `starrocks-mcp` log shows "Started OAuth2 session for user '<name>'".
7. **Rollback.**
   - Execution: `scripts/lakehouse.sh stop-librechat` removes the module from use. Reverting the merge and restarting the platform removes the FE OAuth2 settings.
   - The agent logins stay in StarRocks: they accept only OAuth2 tokens, and only from the agent subnet. Removing them needs a manual `DROP USER` per agent login. There is no script for that.
