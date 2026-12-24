# AI integration validation — 2026-12-24

Tests use disposable databases/accounts unless a deployment smoke test is explicitly identified. Existing owner task data is never used as a write fixture.

| Check | Actual result |
|---|---|
| OAuth discovery, DCR, S256, login/consent/code exchange | Passed over real HTTP |
| MCP discovery and read/create/edit/complete | Passed in a separate official SDK process, protocol 2026-07-28 |
| Access expiry and automatic refresh | Passed, old access forced expired in isolated database, client renewed without new consent |
| New client session / server restart | Passed; persisted credentials and database grant reused |
| Refresh concurrency / replay | Passed: one winner, loser rejected; later old-token reuse revoked family |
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
| Existing browser regression suite | See final deployment update below |
| Migration + restore against copies of Render owner and secondary databases | All pre-existing business rows identical before/after migration and restore |
| ChatGPT and Claude product UI connections | Not executed: no authenticated product UI is available here |

`tests/rendered-html.test.mjs` targets an unrelated legacy JavaScript starter build (`dist/server/index.js`), absent from the current Python deployment checkout. Running the unfiltered JavaScript glob reports that missing build artifact. It is not a test of the deployed Taskline app; the 23 relevant JavaScript tests were run explicitly and passed. No claim is made that the absent starter build was validated.

A fresh Codex session was a real new agent conversation with the installed skill and HTTP MCP server. Its short-lived test credential was issued through the real OAuth authorization flow and supplied only to that process. The skill contains no credentials. Native Codex OAuth login UI was not automated; automatic OAuth renewal/storage was validated with the independent official SDK client instead.

Verified pre-deployment backups:

- Render: `20261224T164637461196Z-scheduled`, verified remotely and as a separate local copy, including both account databases.
- Local service: `20261224T164628997212Z-scheduled`, verified before runtime change.

Deployment results are appended after the public release smoke test.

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
