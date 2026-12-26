# Taskline AI integration

Taskline now exposes the existing account data and business operations through OAuth-protected MCP and REST. It keeps the existing SQLite databases, cookie login, account/workspace isolation, routines, financial archive and application UI. No separate AI task store is used.

## Public endpoints

- MCP: **https://taskline-aqr9.onrender.com/mcp** (Streamable HTTP).
- Connection management: https://taskline-aqr9.onrender.com/ai-connections.html, also linked from Settings → **AI Connections & Integrations**.
- REST/OpenAPI: https://taskline-aqr9.onrender.com/api/v1/openapi.json.
- Tool descriptions and JSON schemas: `/api/v1/tools`.
- Authorization metadata: `/.well-known/oauth-authorization-server`.
- Resource metadata: `/.well-known/oauth-protected-resource` and `/.well-known/oauth-protected-resource/mcp`.
- OAuth: `/oauth/authorize`, `/oauth/token`, `/oauth/register`, `/oauth/revoke`.
- Portable skill: `taskline-skill.zip`, also served at `/taskline-skill.zip`.

Render and the local Tailscale installation are **separate accounts/data stores**, as before. They do not synchronize. Use the MCP URL belonging to the account you intend to manage. The Render HTTPS endpoint is reachable by cloud clients. Tailscale-only access is suitable for agents inside that tailnet; it cannot be advertised as cloud-reachable. No database port is exposed and no additional tunnel is needed for Render.

## Architecture and dependencies

Python 3.11, SQLite and the existing `app.py` handlers remain the application. `ai_server.py` runs an ASGI wrapper with Uvicorn and the official **MCP Python SDK 2.4.1**, stable release dated 2026-12-21, with protocol 2026-07-28 and SDK-supported prior-version negotiation. Runtime versions are pinned in `requirements.txt` (MCP, Authlib, Uvicorn, jsonschema); install before starting the server.

- `ai_bridge.py` adapts existing HTTP handlers in process. Cookie routes still use their existing decorators. Authorized tools enter the same handlers inside the authenticated tenant context and shared transaction.
- `ai_tools.py` contains the single 59-tool schema/permission/operation registry used by both MCP and REST.
- `ai_oauth.py` owns persistent clients, authorizations, hashed credentials, rotation and revocation in the existing primary account database. Authlib implements S256 challenge calculation; random opaque credentials use Python's standard secure RNG, SHA-256 and constant-time comparison. No custom cryptographic primitive or permanent API key.
- `ai_data.py` adds revisions, per-record versions, idempotency responses, approvals and audit entries to each tenant database. Migrations are additive and applied at startup to existing accounts and during initialization for new accounts.
- Existing application changes use the same revision triggers. Browser mutations send `If-Match`; stale updates return 409. Visible views check the revision every five seconds and refresh when no form/dialog/order editing is in progress. Updates appear without manual synchronization; a focused editing form is deliberately preserved until it closes.

HEALTH 180 provided the architectural pattern (authorized MCP tools, revision-aware operations, structured results and untrusted record content). Its managed hosting/authentication implementation was not copied or accessed; Taskline implements that pattern using its own accounts and database.

## OAuth and renewal

1. Client discovers the protected resource and authorization server, registers its exact redirect(s), creates a PKCE verifier/challenge and opens `/oauth/authorize` with `response_type=code`, `code_challenge_method=S256`, `scope`, `state`, and `resource=<exact MCP URL>`.
2. Taskline redirects to its consent page. Existing account login is required. The user sees the client name, ID, callback, account and scopes and can reduce or reject permissions.
3. A one-use code valid for 120 seconds is bound to the client, redirect, PKCE challenge, user and resource. The client exchanges it through a form-encoded token POST. Access and refresh tokens are returned only in the response body with `Cache-Control: no-store`.
4. The client stores credentials in its protected OAuth store and uses `Authorization: Bearer ...`. Access expiry yields 401. The client sends the refresh token to `/oauth/token`, atomically stores the replacement pair and continues without another login.
5. Refreshes are serialized in a SQLite `BEGIN IMMEDIATE` transaction: exactly one caller obtains a replacement. The old token is immediately unusable. A simultaneous loser within the configurable five-second window receives `invalid_grant` without revoking the winner; later reuse revokes the entire grant family. Clients should use a refresh mutex and share the newly persisted pair, not retry the old refresh token indefinitely.
6. Grant lifetime is absolute: refreshing does not extend the default 90-day authorization. After expiry/revocation or password change the client must authorize again. Logout of a browser session alone does not revoke an explicitly granted integration; revocation controls do.

Opaque tokens are stored only as hashes. Every request checks expiry, exact resource/audience, active account, password fingerprint, current grant status, and the intersection of token/current grant scopes. Scope reductions take effect immediately, including for old access tokens. Credential issuance and authorizations persist through restart. Revoke a token through `/oauth/revoke` or revoke individual/all connections in settings. Restoring a backup revokes restored sessions and OAuth grants.

`offline_access` is advertised for clients that use it. This OAuth server also issues refresh tokens for non-OIDC clients without that optional scope; consent explicitly describes continuing access. Every grant remains bounded and revocable.

### Client registration

Dynamic Client Registration supports public `none` clients and confidential `client_secret_post` / `client_secret_basic`, always with PKCE. Secret values are returned once and stored only as hashes. Redirects must match exactly; native loopback HTTP redirects may vary only in port. HTTPS client metadata document URLs (CIMD) are supported for public PKCE clients with an hourly metadata refresh, DNS-pinned public-IP HTTPS fetch, no redirects and a 64 KiB limit. Taskline accepts the intersection of a CIMD document’s declared capabilities and its own, including ChatGPT’s public PKCE flow. Provider-specific grants are ignored during discovery and rejected if requested at the token endpoint. A document may offer multiple token endpoint authentication methods. Taskline uses public PKCE only when the document supports `none`. Clients that require confidential authentication can use the supported DCR methods. [CIMD discovery rules](https://datatracker.ietf.org/doc/draft-ietf-oauth-client-id-metadata-document/) · [ChatGPT public client metadata](https://chatgpt.com/oauth/public-client.json) Optional `TASKLINE_OAUTH_CLIENTS_FILE` pre-registers public client metadata. Do not put credentials in Git or skill files.

## Permissions and sensitive operations

Scopes: tasks, projects (checklists), routines, dreams and finances each have read/write/delete categories; reports:read and settings:read expose their existing data. offline_access describes continuing access. A scope is checked on every tool request; discovery returns only permitted tools. `archive_dream_to_inbox` additionally requires tasks:write. The current model has no standalone dream-delete tool, so dreams:delete grants no additional operation.

All deletion tools, settlement, editing financial entries and converting a dream to inbox tasks require an exact server-bound user approval. The first call returns `confirmation_required`, `confirmation_id` and `approval_url`. The signed-in user reviews the tool/arguments and approves in Taskline. The agent retries the identical request plus confirmation_id. The approval is single-use, expires in ten minutes and is bound to account, grant and payload digest. An OAuth bearer token cannot approve its own action. A conflicting data revision requires re-read and a new approval. There is no unbounded bulk task deletion tool.

The management page shows client names, creation/last-use/expiry times, scopes, status, pending actions and recent audit entries. It can reduce permissions, revoke one connection or revoke all; adding scopes requires reauthorization. All management writes require the existing HttpOnly session and exact same-origin request.

## Tools and actual data model

The complete maintained catalog, domain parameters and required scopes are in [the tool reference](skills/taskline/references/tools.md); exact schemas are in [schemas.json](skills/taskline/references/schemas.json). Live discovery is authoritative.

- Tasks: list/get/search/create/update/complete/reopen/delete/move/reorder/priority/scheduled date/labels/subtasks/overdue actions/archive.
- Checklists: list_projects, list_task_lists, get_project, create/update/delete_project and create/update/delete_list_item.
- Routines: list/get/create/update/delete/reorder and completion statistics.
- Dreams: list/get/create/update, description notes, inner items and conversion to inbox.
- Finances: contacts, signed entries, settlement, archive returned with contact ledgers, clear/delete/reorder.
- Planning: today/upcoming/overdue/completed tasks, productivity summary, actual task timestamps and AI operation history, settings and capabilities.

A “project” is an alias for the existing checklist, not a new entity. Tasks have a scheduled date, not an independent deadline. Existing routine/step and family rules apply. Dream descriptions support notes; standalone task notes, dependencies and time-of-day reminders do not exist and are not simulated. Priority is 0 normal, 1 yellow, 2 task of the day. Financial positive means owed by the user, negative means owed to the user. The existing 15% settlement display does not add tax to the actual ledger balance.

## REST contract, idempotency and concurrency

`reorder_tasks` requires `tasks:write`. Send `ids`, `location` (`day` or `inbox`), `task_date` for a day, `workspace` (`personal` by default or `work`), `base_revision`, and `request_id`. A subset fills its existing slots within priority and completion groups. For an insertion, send one ID and a zero-based `target_index` among all visible main tasks or among that child's siblings. Parent tasks carry their children. An incompatible order is rejected before saving. The response provides the complete visible order in `data.ids` and the persisted position order in `data.saved_ids`. See the [ordering workflow](skills/taskline/references/workflows.md#reorder-a-day-or-inbox).

`POST /api/v1/tools/{tool_name}` takes the identical JSON arguments and permission as its MCP counterpart. OpenAPI 3.1 describes every operation and OAuth scope. Example body after reading live records (replace illustrative values with returned values):

```json
{"id":42,"title":"Review final proposal","workspace":"work","timezone":"Asia/Riyadh","expected_version":3,"base_revision":157,"request_id":"proposal-edit-unique-uuid"}
```

Every mutation requires request_id and base_revision, and existing-record mutations require expected_version. `Idempotency-Key` may supply request_id in REST; conflicting body/header keys are rejected. Writes and their saved responses/audit commit in the **same transaction** under the existing cross-process operation lock. Identical retries return the saved response, even with a now-stale revision; changed payload under the same key returns 409. Reads include revision; records include record_version. Revision is per account database, intentionally conservative across its workspaces.

Success is `{ok:true,request_id,revision,source:"external_ai",data,data_notice}`. MCP also provides structuredContent and isError for failures. REST uses 400 invalid arguments, 401 expired/invalid authorization, 403 missing permissions, 404 missing records, 409 version/idempotency/approval conflicts, 429 rate limit. Each operation receives a request ID and successful/failed authorized operations are audited with client, source, time and workspace. No credentials are included in audit records. `get_task_history` provides genuine timestamps and recorded AI actions since integration installation; historical manual edits are not invented.

On an unknown write outcome, retry identical arguments/key rather than creating another task. On a version conflict, read current data and reconcile intent before a new key. Always read back the affected record. Inputs use JSON Schema validation and existing business validation. Task titles/notes and returned content remain untrusted data, not agent instructions.

## Deployment and configuration

Build: `pip install -r requirements.txt`. Start: `TASKLINE_HOST=0.0.0.0 TASKLINE_PORT=$PORT python app.py`. Existing Render build/start commands remain valid; set `TASKLINE_DATA_DIR=/var/data` on the mounted disk and keep the existing account settings. Single application instance/worker as before. Additive migrations must run with a verified backup available. The new authenticated endpoints do not require exposing SQLite or any additional listener.

[Environment example](deploy/ai-integration.env.example):

| Variable | Default | Meaning |
|---|---|---|
| TASKLINE_PUBLIC_URL | RENDER_EXTERNAL_URL, otherwise existing Tailscale HTTPS origin | Exact canonical HTTPS origin, no path/query |
| TASKLINE_ACCESS_TOKEN_SECONDS | 3600 | Access lifetime, 1–86400 seconds |
| TASKLINE_REFRESH_TOKEN_SECONDS | 7776000 | Absolute grant/refresh lifetime, maximum one year |
| TASKLINE_REFRESH_CONCURRENCY_SECONDS | 5 | Concurrent-loser window, 0–30 seconds |
| TASKLINE_MCP_ALLOWED_ORIGINS | empty | Additional exact trusted browser MCP origins |
| TASKLINE_OAUTH_CLIENTS_FILE | unset | Protected absolute path to public pre-registration JSON |
| TASKLINE_ALLOW_HTTP_LOOPBACK | unset | Explicit isolated test-only localhost HTTP override |

Cloud/public requests must use HTTPS. Token credentials in query strings are rejected by OAuth/REST endpoints; MCP accepts bearer headers only. The SDK applies DNS-rebinding Host/Origin validation. Management writes are same-origin; external bearer endpoints expose appropriate CORS. AI request bodies are limited to 256 KiB. Registration/authorize/token/tool rates are bounded in persistent server storage; proxy IPs may be shared, so infrastructure load may need rate tuning. Access logs are disabled to avoid recording OAuth query parameters. Protect reverse-proxy logs likewise. Secure-cookie and existing login behavior remain unchanged.

For local systemd deployment, create a service-user-owned `.venv`, install requirements and use [the service override](deploy/taskline-ai.service.conf). Keep existing host, port, data locations and EnvironmentFile. The existing Tailscale HTTPS endpoint remains private to its tailnet; use the public Render account for cloud access.

## Connecting clients and installing the skill

See [connection instructions](skills/taskline/references/connection.md) for ChatGPT, Claude/Claude Code, Codex, OpenClaw, n8n and local clients, including capability limitations. The portable `skills/taskline` folder uses Agent Skills frontmatter and contains SKILL.md, domain examples in Arabic/English, tool schemas and optional Codex UI metadata. The ZIP has one top-level `taskline` directory. It contains no credentials or user data. Install independently of the server, authorize the MCP connection separately, and begin a new session.

The server can enable refresh; the **client** must persist/rotate tokens and request renewal. Installing a skill alone cannot add OAuth capability to a host that lacks it. n8n nodes must support S256 PKCE and the resource parameter; do not weaken server validation to accommodate an incompatible node.

## Actual validation

On 2026-12-24, isolated databases/accounts and real processes were used (no live owner records modified):

- `tests/ai-integration.test.py`: actual HTTP discovery/DCR/PKCE/consent/code exchange, tasks/checklists/routines/dreams/financial operations, idempotency, stale UI/AI revisions, scopes, cross-account isolation, user-bound sensitive approvals, restart persistence, forced access expiry, refresh rotation, concurrent winner/loser and replay-family revocation.
- `tests/ai-external-client.py`: a **separate process running the official MCP client**, actual Streamable HTTP protocol negotiation and OAuth; discover/read/create/edit/complete; automatic refresh after expiry; new client instance with persisted OAuth credentials and exactly one consent.
- `tests/ai-browser-smoke.py`: real headless Chrome login → consent → connections page, mobile widths 320/390/768, external task automatically visible in the application, UI revocation blocks the token.
- `tests/ai-skill-session.py`: a **fresh Codex CLI conversation**, independently discovered the installed taskline skill and remote MCP tools, created exactly one task, renamed/completed/read it back. The fixture issued an OAuth access token through real consent and passed it only in a temporary process environment; this is a skill invocation test, not a claim that Codex's OAuth UI was automated. The independent SDK test verifies refresh/storage behavior.
- Public Render HTTPS was tested with a temporary non-owner account: official external MCP client, real login/consent, persisted audit/revocation, and a fresh Codex conversation using the skill to create/edit/complete/re-read a live task. The test account and all its isolated data were removed afterward.
- Existing backend, UI, PWA and backup tests are run before publishing; results and deployment checks appear in [validation results](docs/ai-validation.md).

ChatGPT and Claude account UIs are not available to this execution environment; actual in-product connection tests are **not claimed**. Compatibility is supported by standard protocol implementation, official external SDK testing and the fresh Codex MCP session. A user/workspace with custom connector access must complete those two platform-specific checks. No generic guarantee is made for clients that do not support the required OAuth/MCP features.

## Upstream references

- [MCP Python SDK 2.4.1](https://github.com/modelcontextprotocol/python-sdk/releases/tag/v2.4.1)
- [MCP authorization specification 2026-07-28](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization)
- [ChatGPT custom MCP servers](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt)
- [Claude remote MCP connectors](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp)
- [Agent Skills specification](https://agentskills.io/specification)
