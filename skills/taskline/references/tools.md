# MCP tool reference

Live MCP input schemas override this exported snapshot. Every tool accepts workspace (personal/work), timezone (default Asia/Riyadh) and optional request_id. Every mutation requires request_id and base_revision; existing-record mutations require expected_version. Sensitive operations return confirmation_required until explicitly approved in Taskline.

| Tool | Scope | Purpose | Domain parameters (* required) |
|---|---|---|---|
| `list_tasks` | `tasks:read` | List actual tasks with filters and pagination. | `date`, `from_date`, `to_date`, `location`, `completed`, `query`, `label`, `limit`, `offset` |
| `search_tasks` | `tasks:read` | Search task titles. | `date`, `from_date`, `to_date`, `location`, `completed`, `query *`, `label`, `limit`, `offset` |
| `get_today_tasks` | `tasks:read` | Tasks for the user logical day, including routines. | `date`, `from_date`, `to_date`, `location`, `completed`, `query`, `label`, `limit`, `offset` |
| `get_upcoming_tasks` | `tasks:read` | Upcoming dated tasks, default next 30 days. | `date`, `from_date`, `to_date`, `location`, `completed`, `query`, `label`, `limit`, `offset` |
| `get_completed_tasks` | `tasks:read` | Completed tasks, including cancellation status. | `date`, `from_date`, `to_date`, `location`, `completed`, `query`, `label`, `limit`, `offset` |
| `get_task` | `tasks:read` | Read a task and its subtasks with record versions. | `id *` |
| `get_overdue_tasks` | `tasks:read` | Read follow-up overdue tasks using Taskline rules. | `before` |
| `create_task` | `tasks:write` | Create a task. Read first for base_revision. | `title *`, `task_date`, `location`, `parent_id`, `planning_kind`, `planning_value` |
| `create_subtask` | `tasks:write` | Create a child of an existing task. | `title *`, `parent_id *` |
| `update_task` | `tasks:write` | Update only supplied fields; reject a stale version. | `id *`, `title`, `task_date`, `location`, `parent_id`, `label`, `label_color`, `starred`, `completed`, `cancelled`, `follow_until_complete`, `planning_kind`, `planning_value` |
| `complete_task` | `tasks:write` | Set task completion through existing family/routine rules. | `id *` |
| `reopen_task` | `tasks:write` | Set task completion through existing family/routine rules. | `id *` |
| `delete_task` | `tasks:delete` | Delete a task/family after explicit approval in Taskline. | `id *` |
| `move_task` | `tasks:write` | Move task between day and inbox; retains application family rules. | `id *`, `location *`, `task_date` |
| `reorder_tasks` | `tasks:write` | Atomically reorder selected task families or siblings. Returns full visible `ids` and persisted `saved_ids`. | `ids *`, `location *`, `task_date` (required for day), `target_index` (one ID only) |
| `set_task_priority` | `tasks:write` | 0 normal, 1 yellow priority, 2 task of day; existing limits apply. | `id *`, `starred *` |
| `set_task_due_date` | `tasks:write` | Set the scheduled date (Taskline has no separate deadline field). | `id *`, `task_date *` |
| `set_task_label` | `tasks:write` | Assign a label to a task. | `id *`, `label *`, `label_color` |
| `list_labels` | `tasks:read` | Read existing task labels. | — |
| `move_overdue_task` | `tasks:write` | Move an overdue family to today or inbox, ignore it, or complete in its original date. | `id *`, `action *`, `target_date`, `original_date` |
| `archive_task` | `tasks:write` | Archive a completed task in its completion day. | `id *` |
| `list_projects` | `projects:read` | Read Taskline checklists. Projects are aliases of existing checklists, not a separate entity. | — |
| `list_task_lists` | `projects:read` | Read Taskline checklists. Projects are aliases of existing checklists, not a separate entity. | — |
| `get_project` | `projects:read` | Read one existing checklist and its items. | `id *` |
| `create_project` | `projects:write` | Manage an existing Taskline checklist. | `title *` |
| `update_project` | `projects:write` | Manage an existing Taskline checklist. | `id *`, `title *` |
| `delete_project` | `projects:delete` | Manage an existing Taskline checklist. | `id *` |
| `create_list_item` | `projects:write` | Add an item to a checklist. | `list_id *`, `title *` |
| `update_list_item` | `projects:write` | Edit or complete a checklist item. | `id *`, `title`, `completed` |
| `delete_list_item` | `projects:delete` | Delete one checklist item after approval. | `id *` |
| `list_routines` | `routines:read` | Read recurring definitions and their steps. | — |
| `get_routine` | `routines:read` | Read one routine. | `id *` |
| `create_routine` | `routines:write` | Manage recurrence using the existing scheduler. | `title *`, `start_date *`, `frequency *`, `interval_value`, `weekdays`, `month_day`, `year_month`, `year_day`, `end_mode`, `end_value`, `follow_until_complete`, `active`, `steps` |
| `update_routine` | `routines:write` | Manage recurrence using the existing scheduler. | `title`, `start_date`, `frequency`, `interval_value`, `weekdays`, `month_day`, `year_month`, `year_day`, `end_mode`, `end_value`, `follow_until_complete`, `active`, `steps`, `id *` |
| `delete_routine` | `routines:delete` | Archive a routine using existing occurrence handling. | `id *` |
| `get_routine_statistics` | `reports:read` | Read actual routine completion percentages. | `days`, `routine_id` |
| `list_dreams` | `dreams:read` | Read dreams and their inner tasks. | `archived` |
| `get_dream` | `dreams:read` | Read one dream and its description (notes). | `id *` |
| `create_dream` | `dreams:write` | Create a dream. | `title *`, `expected_year` |
| `update_dream` | `dreams:write` | Edit dream title, description/notes or expected year. | `id *`, `title`, `description`, `expected_year` |
| `create_dream_item` | `dreams:write` | Create a dream inner task. | `dream_id *`, `title *` |
| `update_dream_item` | `dreams:write` | Complete/reopen a dream inner task. | `id *`, `completed *` |
| `archive_dream_to_inbox` | `dreams:write` | Convert a dream and its inner tasks to inbox tasks. | `id *` |
| `list_financial_contacts` | `finances:read` | Read debt contacts, balances, current entries and archive. Feature must be enabled. | — |
| `get_financial_contact` | `finances:read` | Read a debt contact. | `id *` |
| `create_financial_contact` | `finances:write` | Create/rename a debt contact. | `title *` |
| `rename_financial_contact` | `finances:write` | Create/rename a debt contact. | `title *`, `id *` |
| `create_financial_entry` | `finances:write` | Record signed amount: positive owed by you, negative owed to you. | `list_id *`, `title *`, `amount *`, `entry_date *` |
| `update_financial_entry` | `finances:write` | Edit a transaction or settlement; may reopen its archived balance. | `list_id *`, `id *`, `title *`, `amount *`, `entry_date *` |
| `settle_financial_contact` | `finances:write` | Settle the exact balance; tax is display-only. Requires user approval. | `id *`, `balance_cents *`, `entry_date *` |
| `delete_financial_entry` | `finances:delete` | Delete financial data only after approval in Taskline. | `list_id *`, `id *` |
| `clear_financial_contact` | `finances:delete` | Delete financial data only after approval in Taskline. | `id *` |
| `delete_financial_contact` | `finances:delete` | Delete financial data only after approval in Taskline. | `id *` |
| `reorder_financial_contacts` | `finances:write` | Save the complete ordered list of contact IDs. | `ids *` |
| `reorder_routines` | `routines:write` | Save order of all active routines. | `ids *` |
| `get_productivity_summary` | `reports:read` | Count actual ordinary and routine tasks, completions and cancellations in a date range. | `from_date`, `to_date` |
| `get_task_history` | `tasks:read` | Read actual task timestamps and recorded AI actions; no invented historical edits. | `id *` |
| `get_settings` | `settings:read` | Read application feature and day-boundary settings (no credentials). | — |
| `get_capabilities` | `tasks:read` | Discover supported entities and limitations. | — |

Exact types, enums, constraints and required fields are in [schemas.json](schemas.json). Read only the relevant tool entry when needed.

Success: `{ok, request_id, revision, source: "external_ai", data, data_notice}`. Record objects contain `record_version`. Lists may return arrays or `{items,total,offset}`; financial mutations return the whole contact ledger. Failure: `{ok:false,request_id,error:{code,message,...}}`. MCP failures set `isError`; REST uses HTTP 400/401/403/409/429 as appropriate.
