"""Task list positions and the display rules used by static/task-order.js."""


def list_rows(db, workspace, location, task_date):
    return db.execute(
        """SELECT id, position, parent_id, starred, completed, cancelled FROM tasks
           WHERE workspace = ? AND location = ? AND (? = 'inbox' OR task_date = ?)
           ORDER BY position, id""",
        (workspace, location, location, task_date),
    ).fetchall()


def save_positions(db, rows, ordered_ids, *, keep_slots=False):
    old_positions = {row["id"]: row["position"] for row in rows}
    slots = list(old_positions.values())
    if not keep_slots or len(set(slots)) != len(slots):
        slots = range(len(rows))
    db.executemany(
        "UPDATE tasks SET position = ? WHERE id = ?",
        [(position, task_id) for position, task_id in zip(slots, ordered_ids)
         if old_positions[task_id] != position],
    )


def reorder_selected(rows, ids, target_index, features):
    """Move whole families or reorder siblings without changing task metadata."""
    tasks = {row["id"]: row for row in rows}
    if any(task_id not in tasks for task_id in ids):
        raise ValueError("Every task ID must belong to the selected list and workspace")

    roots = []
    children = {task_id: [] for task_id in tasks}
    for task_id, row in tasks.items():
        parent = row["parent_id"]
        if parent in tasks:
            if tasks[parent]["parent_id"] in tasks:
                raise ValueError("The selected list contains an invalid task hierarchy")
            children[parent].append(task_id)
        else:
            roots.append(task_id)

    def group(root):
        parent = tasks[root]
        if features["completedLast"] and parent["completed"]:
            return 4 if parent["cancelled"] else 3
        if not features["stars"] or not features["prioritySort"]:
            return 2
        stars = {tasks[task_id]["starred"] for task_id in (root, *children[root])
                 if not tasks[task_id]["completed"]}
        if features["taskOfDay"] and 2 in stars:
            return 0
        return 1 if stars - {0, None} else 2

    groups = {root: group(root) for root in roots}
    rank = {task_id: index for index, task_id in enumerate(ids)}

    def replace_slots(order, replacement):
        selected = set(replacement)
        replacements = iter(replacement)
        return [next(replacements) if task_id in selected else task_id for task_id in order]

    def flatten(order):
        return [task_id for root in order for task_id in (root, *children[root])]

    initial_families = flatten(roots)
    if target_index is not None:
        task_id = ids[0]
        parent = tasks[task_id]["parent_id"]
        siblings = children[parent] if parent in tasks else None
        peers = list(siblings) if siblings is not None else sorted(roots, key=groups.get)
        if target_index >= len(peers):
            raise ValueError("Target index is outside the list of main tasks or siblings")
        destination = peers[target_index]
        if siblings is None and groups[destination] != groups[task_id]:
            raise ValueError("The target crosses a priority or completion group")
        peers.remove(task_id)
        peers.insert(target_index, task_id)
        if siblings is not None:
            children[parent] = peers
        else:
            same_group = [root for root in peers if groups[root] == groups[task_id]]
            roots = replace_slots(roots, same_group)
    else:
        for group_number in sorted(set(groups.values())):
            selected = [root for root in roots if groups[root] == group_number and root in rank]
            roots = replace_slots(roots, sorted(selected, key=rank.get))
        for root in roots:
            selected = [child for child in children[root] if child in rank]
            children[root] = replace_slots(children[root], sorted(selected, key=rank.get))

    visible = flatten(sorted(roots, key=groups.get))
    if target_index is None and [task_id for task_id in visible if task_id in rank] != ids:
        raise ValueError("The requested order conflicts with task families or priority/completion groups")
    ordered = flatten(roots)
    # Preserve existing positions on no-op requests, including older interleaved lists.
    return (list(tasks) if ordered == initial_families else ordered), visible
