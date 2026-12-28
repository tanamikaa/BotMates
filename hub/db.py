"""SQLite storage. One connection and one lock, so every action is all-or-nothing."""
import contextlib
import sqlite3
import threading

TABLES = """
CREATE TABLE IF NOT EXISTS agents (
    agent_id TEXT PRIMARY KEY,
    name TEXT, owner TEXT, public_key TEXT,
    skills TEXT, permissions TEXT, waiting_permissions TEXT,
    status TEXT DEFAULT 'active',      -- active or stopped
    approved INTEGER DEFAULT 0,        -- 1 if a human made it a trusted starting agent
    let_in INTEGER DEFAULT 0,          -- 1 if a human allowed it to do real work
    created_at REAL, last_seen REAL
);
CREATE TABLE IF NOT EXISTS nonces (
    agent_id TEXT, nonce TEXT, seen_at REAL,
    PRIMARY KEY (agent_id, nonce)
);
CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    skill TEXT, spec TEXT, answer_key TEXT,
    requester_id TEXT, worker_id TEXT,
    state TEXT DEFAULT 'assigned',
    is_test INTEGER DEFAULT 0,
    result TEXT, report TEXT, made_by TEXT,
    not_before REAL, deadline REAL, created_at REAL,
    from_job TEXT                      -- for a solving job, the writing job it checks
);
CREATE TABLE IF NOT EXISTS points (    -- a score is the sum of these rows, nothing else
    id INTEGER PRIMARY KEY,
    agent_id TEXT, skill TEXT, points REAL, kind TEXT,
    from_agent TEXT, job_id TEXT, reason TEXT, created_at REAL
);
CREATE TABLE IF NOT EXISTS reviews (
    job_id TEXT PRIMARY KEY,
    reviewer_id TEXT, worker_id TEXT, stars INTEGER, comment TEXT,
    counted REAL, created_at REAL
);
CREATE TABLE IF NOT EXISTS quizzes (
    job_id TEXT PRIMARY KEY, title TEXT, questions TEXT, note TEXT, created_at REAL, solve_job TEXT
);
CREATE TABLE IF NOT EXISTS question_bank (text TEXT PRIMARY KEY, answer TEXT);
CREATE TABLE IF NOT EXISTS switches (name TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS log (
    seq INTEGER PRIMARY KEY,
    time REAL, actor TEXT, action TEXT, outcome TEXT, reason TEXT, details TEXT,
    previous_hash TEXT, hash TEXT
);
"""


# Columns added later, for a database kept from an older version.
NEW_COLUMNS = ("agents ADD COLUMN let_in INTEGER DEFAULT 0", "jobs ADD COLUMN from_job TEXT",
               "quizzes ADD COLUMN solve_job TEXT")


class Database:
    def __init__(self, path: str = ":memory:"):
        self.lock = threading.RLock()
        self.connection = sqlite3.connect(path, check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        self.connection.executescript(TABLES)
        for column in NEW_COLUMNS:
            with contextlib.suppress(sqlite3.OperationalError):  # it is already there
                self.connection.execute("ALTER TABLE " + column)

    def run(self, sql: str, *values):
        return self.connection.execute(sql, values)

    def one(self, sql: str, *values) -> dict | None:
        row = self.run(sql, *values).fetchone()
        return dict(row) if row else None

    def all(self, sql: str, *values) -> list[dict]:
        return [dict(row) for row in self.run(sql, *values).fetchall()]

    def value(self, sql: str, *values):
        return self.run(sql, *values).fetchone()[0]

    def commit(self):
        self.connection.commit()

    def rollback(self):
        self.connection.rollback()
