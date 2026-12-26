# AI integration validation — 2026-12-24

Tests use disposable databases/accounts unless a deployment smoke test is explicitly identified. Existing owner task data is never used as a write fixture.

| Check | Actual result |
|---|---|
| OAuth discovery, DCR, S256, login/consent/code exchange | Passed over real HTTP |
| MCP discovery and read/create/edit/complete | Passed in a separate official SDK process, protocol 2026-07-28 |
| Access expiry and automatic refresh | Passed, old access forced expired in isolated database, client renewed without new consent |
| New client session / server restart | Passed; persisted credentials and database grant reused |
| Refresh concurrency / replay | Passed: one winner, loser rejected; later old-token reuse revoked family |
| Invalid timezone/title/request ID and request tracing | Passed: structured failures, unchanged business revision on rejected write, matching response/header request IDs |
| Idempotency / stale browser and AI revisions | Passed; one saved task on replay, changed payload/stale edits rejected |
| Scope/account isolation and revocation | Passed, including scope reduction and other-user denial |
| Sensitive action approval | Passed; bearer cannot approve, other account denied, exact user-approved settlement/delete executed |
| Checklists/items, routine definitions, dream notes/items, financial settlement | Passed through actual app handlers |
| Real Chrome consent, connection UI, mobile widths 320/390/768 | Passed |
| External write appears automatically in browser | Passed without manual synchronization |
| Agent Skill validation and independent ZIP | Passed skill-creator validator; six portable files, no account records/credentials |
| Fresh Codex conversation with skill and MCP | Passed: discover → search → create one task → rename → complete → re-read |
| Existing Python backend suites | All 11 suites passed after updating the old-schema fixture to remove revision triggers before simulating the legacy schema |
| PWA/calendar/task ordering/theme JavaScript | 23 tests passed |
| Existing browser regression suite | Passed in both languages, light/dark, personal/work and five viewport sizes, including settings, overdue, cancellation and routine drag ordering |
| Migration + restore against copies of Render owner and secondary databases | All pre-existing business rows identical before/after migration and restore |
| ChatGPT and Claude product UI connections | Not executed: no authenticated product UI is available here |

`tests/rendered-html.test.mjs` targets an unrelated legacy JavaScript starter build (`dist/server/index.js`), absent from the current Python deployment checkout. Running the unfiltered JavaScript glob reports that missing build artifact. It is not a test of the deployed Taskline app; the 23 relevant JavaScript tests were run explicitly and passed. No claim is made that the absent starter build was validated.

A fresh Codex session was a real new agent conversation with the installed skill and HTTP MCP server. Its short-lived test credential was issued through the real OAuth authorization flow and supplied only to that process. The skill contains no credentials. Native Codex OAuth login UI was not automated; automatic OAuth renewal/storage was validated with the independent official SDK client instead.

Verified pre-deployment backups:

- Render: `20261224T164637461196Z-scheduled`, verified remotely and as a separate local copy, including both account databases.
- Local service: `20261224T164628997212Z-scheduled`, verified before runtime change.

## Public deployment result

GitHub main received implementation commit `0c479d1`; Render served that commit over its public HTTPS endpoint. The following production checks passed using a newly created non-owner test account:

- OAuth discovery reports the exact public Render issuer and S256 support.
- The public OpenAPI document exposes 58 operations; downloaded skill ZIP matches the packaged bytes.
- Actual Taskline login, dynamic client registration, consent and code exchange succeeded.
- A separate official MCP SDK client discovered tools, read/created/edited/completed a task, and resumed in another client session with stored OAuth credentials and one consent.
- A **new Codex conversation against the live Render MCP endpoint** loaded the taskline skill, created exactly one personal inbox task, renamed/completed it and read it back. The isolated test used an OAuth-issued temporary process credential, not a static API key embedded in the skill.
- The production audit contained the successful operations; revoking all test connections succeeded.
- The temporary account, its OAuth grants/tokens/clients/sessions and its isolated data directory were removed. No existing user's business records were modified by these probes.

The local systemd service was also upgraded to the pinned virtualenv runtime and is active; direct service discovery returns the configured Tailscale HTTPS issuer. This environment could not resolve that private Tailscale hostname, so a local-hostname HTTPS end-to-end test is not claimed. Public Render HTTPS was tested as described above.

After the final documentation and tool-discovery permission correction, the latest GitHub commit and Render runtime are checked again before delivery.

## Reproduce

```sh
python -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pip install websocket-client
.venv/bin/python tests/ai-integration.test.py
.venv/bin/python tests/ai-browser-smoke.py
# Requires an already signed-in Codex CLI; new session, isolated server/account:
.venv/bin/python tests/ai-skill-session.py
node --test tests/pwa.test.mjs tests/month-calendar.test.mjs tests/task-order.test.mjs tests/theme.test.mjs
```

Browser tests require Google Chrome. Existing tests that invoke `python3` in a subprocess should run with the venv's `bin` first in PATH. Full manual platform acceptance still requires adding the public MCP URL to each intended ChatGPT/Claude workspace, completing consent, invoking a tool and revisiting in a new conversation.

## Task reorder — 2026-12-26

- The server test applies a partial daily reorder, moves a family and a sibling to explicit positions, and reorders the work inbox across different task dates. It compares task records before and after, checks read-only and cross-account isolation, and verifies rejection of invalid IDs, incompatible display orders, stale revisions, and conflicting retries. Two competing requests based on one revision produce one committed order.
- The Chrome smoke test discovers and calls `reorder_tasks` over OAuth MCP. The open personal day and work inbox show the committed order without navigation or a manual refresh after the write. Existing browser and JavaScript tests still cover manual reordering and grouped display.
