"""Shared transactional revisions for browser and external changes (no shadow data)."""
import contextvars

TRANSACTION = contextvars.ContextVar('taskline_ai_transaction', default=None)
TABLES = ('tasks', 'checklists', 'checklist_items', 'routines', 'routine_steps',
          'routine_occurrences', 'dreams', 'dream_items', 'debt_lists', 'debt_entries', 'app_settings')


class TransactionConnection:
    def __init__(self, db):
        self.db = db
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def execute(self, sql, parameters=()):
        if sql.strip().upper() == 'BEGIN IMMEDIATE':
            return self.db.execute('SELECT 1')
        return self.db.execute(sql, parameters)
    def __getattr__(self, key):
        return getattr(self.db, key)
    def close(self):
        pass


def initialize(db):
    db.executescript('''CREATE TABLE IF NOT EXISTS ai_state(id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL);
        INSERT OR IGNORE INTO ai_state VALUES(1,0);
        CREATE TABLE IF NOT EXISTS ai_versions(entity TEXT, record_id INTEGER, version INTEGER NOT NULL,
            PRIMARY KEY(entity,record_id));
        CREATE TABLE IF NOT EXISTS ai_requests(grant_id TEXT, request_id TEXT, digest TEXT NOT NULL,
            response TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(grant_id,request_id));
        CREATE TABLE IF NOT EXISTS ai_audit(id INTEGER PRIMARY KEY, grant_id TEXT, client_name TEXT,
            request_id TEXT, tool TEXT, workspace TEXT, status TEXT, revision INTEGER, record_id INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS ai_approvals(id TEXT PRIMARY KEY, grant_id TEXT, user_id INTEGER,
            digest TEXT, summary TEXT, expires_at INTEGER, approved INTEGER DEFAULT 0, consumed INTEGER DEFAULT 0);''')
    for table in TABLES:
        columns = [r[1] for r in db.execute(f'PRAGMA table_info({table})')]
        if not columns or 'id' not in columns:
            continue
        for event in ('INSERT', 'UPDATE', 'DELETE'):
            name = f'ai_version_{table}_{event.lower()}'
            ref = 'OLD' if event == 'DELETE' else 'NEW'
            condition = 'WHEN NOT (' + ' AND '.join(f'OLD."{c}" IS NEW."{c}"' for c in columns) + ')' if event == 'UPDATE' else ''
            db.execute(f'''CREATE TRIGGER IF NOT EXISTS {name} AFTER {event} ON {table} {condition} BEGIN
                UPDATE ai_state SET revision=revision+1 WHERE id=1;
                INSERT INTO ai_versions(entity,record_id,version) VALUES('{table}',{ref}.id,1)
                ON CONFLICT(entity,record_id) DO UPDATE SET version=version+1;
            END''')


def revision(db):
    row = db.execute('SELECT revision FROM ai_state WHERE id=1').fetchone()
    return row[0] if row else 0


def version(db, table, record_id):
    row = db.execute('SELECT version FROM ai_versions WHERE entity=? AND record_id=?', (table, record_id)).fetchone()
    return row[0] if row else 0
