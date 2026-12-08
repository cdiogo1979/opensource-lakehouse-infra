# Integration Test Instructions (live)

The setup is the Build steps in `build-instructions.md`. Scenarios run in a browser at http://127.0.0.1:3080, signed in as a Keycloak user in a tpch product group.

## Scenarios
1. **Sign-in**: LibreChat redirects to Keycloak (client `librechat`, PKCE). The user comes back signed in, and the Lakehouse Data Agent spec is preselected.
2. **Models**: the agent calls `list_models` and `describe_model` (semantic-models, shared connection).
3. **Per-person StarRocks**:
   - The first query makes the agent call `oauth2_login` and show a Keycloak link.
   - After the user signs in there, `read_query` runs as that user, from the agent subnet `10.250.250.%`, with only their roles.
   - The LibreChat log shows a connection for that user only. The StarRocks MCP log shows "Started OAuth2 session for user '<name>'".
4. **Read only**: asking to delete or change data is refused, by the agent's instructions and by the statement guard.
5. **Start and stop**: `stop-librechat` stops only the four module services. `start-librechat` brings them back, and the conversations are kept in volume `librechat-mongodb`.
6. **Memory**: `docker stats` under use stays within the limits (640m, 384m, 256m, 256m).
