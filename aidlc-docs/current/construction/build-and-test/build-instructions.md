# Build Instructions: openmetadata-glossary-stewardship

From the worktree (`om-glossary`):
1. `scripts/verify/glossary-mcp-tests.sh`: builds `local/lakehouse-glossary-mcp:1.0.0` and runs its tests in the image.
2. `python3 scripts/setup/assemble-agent-instructions.py --check`: the Glossary Steward's instructions in `librechat.yaml` match the skill files.
3. `docker compose -f compose.core.yml -f compose.starrocks.yml -f compose.openmetadata.yml -f compose.librechat.yml --profile librechat --profile openmetadata config --quiet`.
4. `librechat.yaml` against LibreChat's own schema, offline: `docker run --rm --network none -v $PWD/infra/librechat/librechat.yaml:/tmp/c.yaml:ro --entrypoint node local/lakehouse-librechat:v0.8.9 -e '<configSchema.safeParse(js-yaml load)>'`.
