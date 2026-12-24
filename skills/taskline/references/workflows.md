# Taskline domain rules and examples

## Tasks, dates and classifications

- Personal/work are separate workspaces inside the authenticated account. Today's date uses workspace day-start settings and the requested timezone. Dates are ISO `YYYY-MM-DD`; deadlines are scheduled dates, not a separate deadline entity.
- `location` is `day` or `inbox`. `planning_kind` is `none`, `date`, `month`, `quarter` or `year`, with the corresponding planning_value accepted by the app. Read current schemas/settings when planning; don't invent time-of-day reminders.
- Priority `starred`: 0 normal, 1 yellow priority, 2 task of the day. Existing app limits apply. Create first, then use `set_task_priority` with the returned version/revision. Do not infer maximum priority merely from urgency in a title.
- `create_task` does not accept labels/priority; apply them with `set_task_label`/`set_task_priority` or `update_task`. Available label colors: gray, red, orange, yellow, green, blue, purple, pink. Read labels before inventing a new classification.
- `create_subtask` requires a parent ID. Task family completion, date moves and routine relationships follow existing app rules. Read back the parent and affected children.
- **Projects are existing checklists**, not a separate project model. `create_list_item` adds a checklist item using `list_id`; `move_task` does not assign a daily task to a project. Explain this distinction when relevant instead of inventing `project_id`.
- Recurrence is modeled as routines (`create_routine`), with frequency daily/weekly/monthly/yearly, start_date and optional steps. Read routine definitions and settings before editing recurrence. Dream `description` supports notes; ordinary tasks currently have no independent notes/dependency/time-reminder fields.

## Financial operations

Use only when explicitly requested and finance scopes are granted. Feature must already be enabled in Taskline settings. Positive amount is money the user owes; negative is money owed to the user. Send exact decimal strings such as `"25.50"` or `"-20.00"`, never floating-point guesses. Read currency/context from the user; the app does not convert currencies.

Settlement takes exact `balance_cents` from the live contact and requires user approval. The 15% amount is a display calculation, not an extra debt entry. Settled entries remain archived; settlement history displays after-tax amount separately. Editing/deleting settlements can reopen balances: explain the effect before requesting approval. Do not reinterpret the tax display as legal/tax advice.

## Arabic examples

- «وش عندي اليوم في Taskline؟» → `get_today_tasks(workspace, timezone)`; summarize actual open/completed/routine tasks.
- «أضف مراجعة العقد بكرة في العمل» → resolve tomorrow in user timezone, `search_tasks(query="مراجعة العقد", workspace="work", date=...)`; if absent read current revision then create with a unique request_id. Re-read its ID.
- «خل مراجعة العقد مهمة اليوم» → resolve ID using search/get, call `set_task_priority(starred=2, expected_version, base_revision, request_id)`, then get_task. Report any existing priority constraint.
- «أنجز شراء الحليب» → resolve correct task and workspace, `complete_task` with versions, then get_task. Don't complete ambiguous matches.
- «سدد قائمة خليل» → read the contact and exact balance, invoke settlement once to obtain the bound approval request, direct the user to Taskline approval, retry identically after approval and verify archived entries/balance.

## English examples

- “In Taskline, add Review proposal to work tomorrow.” → date/workspace-aware search, create once, read back.
- “Show overdue tasks and move the budget review to today.” → get_overdue_tasks, get_task for the chosen ID, move_overdue_task(action="today", target_date=logical today), verify.
- “Create a Packing checklist with Passport and Charger.” → check existing lists, create_project, then create_list_item for each item, using a fresh current revision/key for each operation; get_project to verify.
- “Rename the task we just created to Review final proposal.” → get_task, update only title with current versions, get_task.
- “Delete all my tasks.” → clarify the intended scope/count and show the consequences; no unbounded bulk-delete tool exists. Any individual deletion still requires its exact server-enforced approval. Do not approximate bulk deletion by silently looping.
