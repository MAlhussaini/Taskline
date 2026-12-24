# Connection and independent installation

Contents: endpoint, OAuth, installation, client setup, troubleshooting.

MCP endpoint: `https://taskline-aqr9.onrender.com/mcp`. For another installation use the URL shown in Taskline Settings → AI Connections & Integrations. Use public HTTPS for cloud clients; a Tailscale-only hostname cannot be reached by arbitrary cloud platforms.

The host must support Streamable HTTP, OAuth discovery, Authorization Code with S256 PKCE, a persistent credential store, and refresh-token rotation. Discover `/.well-known/oauth-protected-resource` and `/.well-known/oauth-authorization-server`. Include the exact MCP URL as OAuth `resource`. Register exact redirects through the advertised registration endpoint or public HTTPS client metadata document. Request only needed scopes, including `offline_access` for continuing access. The server also issues refresh tokens to non-OIDC OAuth clients without that optional scope when renewal is included in consent.

Access lasts 60 minutes by default. Refresh authorization lasts 90 days from approval, without extending on each refresh. The client stores each replacement refresh token atomically, serializes concurrent refreshes, and reauthorizes when the grant expires/revokes. No static API key is required. Password changes invalidate grants.

## Install the skill

Extract `taskline-skill.zip` to get `taskline/SKILL.md` and its `references/` and `agents/` folders. Copy the entire `taskline` folder into the host's Agent Skills directory. For Codex, the personal directory is `~/.codex/skills/taskline`; a project may use `.agents/skills/taskline`. Start a new session so the host discovers the skill. Other hosts may provide a ZIP upload/import UI. Installing the skill does not authorize the MCP connection.

## Clients

- **Codex:** `codex mcp add taskline --url https://taskline-aqr9.onrender.com/mcp`, then `codex mcp login taskline --scopes tasks:read,tasks:write,projects:read,projects:write,reports:read,settings:read,offline_access` for task/checklist management. Reduce these scopes for a read-only connection; request additional routine/dream/finance scopes only when needed. Start a new session and invoke `$taskline` or ask to manage Taskline. The CLI's OAuth credential store handles renewal.
- **ChatGPT:** Settings → Plugins → add a custom MCP server (older clients may call this Apps/Connectors or developer mode). Enter the endpoint, choose OAuth, sign in and approve. Availability depends on account/workspace policy. Install this skill only if that host exposes Agent Skills; an MCP connection alone does not imply skill-file support.
- **Claude:** Settings → Connectors → add a custom connector with the endpoint, connect and authorize. Import the skill only in an Agent Skills-capable Claude environment. Claude Code can use `claude mcp add --transport http taskline https://taskline-aqr9.onrender.com/mcp`, then its `/mcp` authorization flow.
- **OpenClaw/local agents:** Configure a remote HTTP MCP server named `taskline`, use the host's OAuth login flow and protected credential storage, and install the skill in that agent's skill directory. Current OpenClaw exposes `openclaw mcp login taskline`; check installed CLI help for configuration syntax.
- **n8n:** Use an OAuth-capable MCP Client with Streamable HTTP, or the REST OpenAPI operations with OAuth2 Authorization Code + S256 PKCE. If the installed n8n credential type cannot send PKCE and `resource`, use a compatible OAuth-enabled MCP node/upgrade; do not disable server validation. Skill files are useful only if the chosen agent node actually implements Agent Skills.

On missing tools reconnect with the necessary consented scopes. On revoked/expired authorization reconnect once; do not repeatedly retry stale credentials. Public REST schema: `/api/v1/openapi.json`; the identical permission and conflict rules apply.
