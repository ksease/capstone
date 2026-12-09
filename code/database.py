import sqlite3
import os
import sys
from pathlib import Path

def database_path():
    """Keep packaged user data outside PyInstaller's temporary extraction folder."""
    if getattr(sys, "frozen", False):
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "AntiMatch" / "antimatch.db"
    return Path(__file__).resolve().parent.parent / "antimatch.db"


DB_NAME = database_path()

def get_connection():
    Path(DB_NAME).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_NAME)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def clear_data():
    """Remove all quiz data together while keeping the database schema."""
    conn = get_connection()
    try:
        with conn:
            for table in ("app_errors", "answer_equivalences", "report_snapshots", "scores", "answer_key", "responses", "participants", "questions", "original_files", "quiz_runs"):
                conn.execute(f"DELETE FROM {table}")
    finally:
        conn.close()


def create_tables():
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS quiz_runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        quiz_name TEXT NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS participants (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        quiz_run_id INTEGER NOT NULL,
        name TEXT,
        email TEXT,
        submitted_at TEXT,
        FOREIGN KEY (quiz_run_id) REFERENCES quiz_runs(id)
    )
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS questions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        quiz_run_id INTEGER NOT NULL,
        question_text TEXT NOT NULL,
        question_order INTEGER NOT NULL,
        FOREIGN KEY (quiz_run_id) REFERENCES quiz_runs(id)
    )
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS responses (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        participant_id INTEGER NOT NULL,
        question_id INTEGER NOT NULL,
        raw_response TEXT,
        normalized_response TEXT,
        FOREIGN KEY (participant_id) REFERENCES participants(id),
        FOREIGN KEY (question_id) REFERENCES questions(id)
    )
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS answer_key (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        question_id INTEGER NOT NULL,
        normalized_response TEXT NOT NULL,
        is_correct INTEGER NOT NULL,
        canonical_response TEXT,
        UNIQUE(question_id, normalized_response),
        FOREIGN KEY (question_id) REFERENCES questions(id)
    )
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS scores (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        participant_id INTEGER NOT NULL,
        question_id INTEGER NOT NULL,
        score INTEGER NOT NULL,
        FOREIGN KEY (participant_id) REFERENCES participants(id),
        FOREIGN KEY (question_id) REFERENCES questions(id)
    )
    """)

    _ensure_column(cursor, "participants", "submitted_at", "submitted_at TEXT")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS original_files (
            quiz_run_id INTEGER PRIMARY KEY REFERENCES quiz_runs(id),
            filename TEXT NOT NULL,
            imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            sha256 TEXT NOT NULL,
            content BLOB NOT NULL
        )
    """)
    # NULL means unreviewed; 0 and 1 are the incorrect and correct pools.
    columns = {row[1] for row in cursor.execute("PRAGMA table_info(answer_key)")}
    if "review_notes" not in columns:
        cursor.execute("""
            CREATE TABLE answer_key_updated (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question_id INTEGER NOT NULL REFERENCES questions(id),
                normalized_response TEXT NOT NULL,
                is_correct INTEGER CHECK (is_correct IN (0, 1) OR is_correct IS NULL),
                canonical_response TEXT,
                review_notes TEXT NOT NULL DEFAULT '',
                review_status TEXT GENERATED ALWAYS AS (
                    CASE WHEN is_correct = 1 THEN 'correct'
                         WHEN is_correct = 0 THEN 'incorrect'
                         ELSE 'pending' END
                ) VIRTUAL,
                UNIQUE(question_id, normalized_response)
            )
        """)
        cursor.execute("""
            INSERT INTO answer_key_updated
                (id, question_id, normalized_response, is_correct, canonical_response)
            SELECT id, question_id, normalized_response, is_correct, canonical_response
            FROM answer_key
        """)
        cursor.execute("DROP TABLE answer_key")
        cursor.execute("ALTER TABLE answer_key_updated RENAME TO answer_key")
    cursor.execute("""
        INSERT OR IGNORE INTO answer_key (question_id, normalized_response, canonical_response)
        SELECT question_id, normalized_response, MIN(raw_response)
        FROM responses GROUP BY question_id, normalized_response
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS answer_equivalences (
            question_id INTEGER NOT NULL REFERENCES questions(id),
            alias TEXT NOT NULL,
            target TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (question_id, alias),
            CHECK (alias != target)
        )
    """)
    cursor.execute("""
        CREATE VIEW IF NOT EXISTS effective_responses AS
        SELECT r.id, r.participant_id, r.question_id, r.raw_response,
               COALESCE(e.target, r.normalized_response) AS normalized_response,
               r.normalized_response AS base_normalized_response
        FROM responses r LEFT JOIN answer_equivalences e
            ON e.question_id=r.question_id AND e.alias=r.normalized_response
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS app_errors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            category TEXT NOT NULL,
            message TEXT NOT NULL,
            details TEXT NOT NULL DEFAULT '',
            resolved INTEGER NOT NULL DEFAULT 0
        )
    """)
    cursor.execute('CREATE INDEX IF NOT EXISTS response_groups ON responses(question_id, normalized_response)')
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS report_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            quiz_run_id INTEGER NOT NULL REFERENCES quiz_runs(id),
            created_at TEXT NOT NULL,
            rules_version TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            sha256 TEXT NOT NULL
        )
    """)
    cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS report_snapshots_no_update
        BEFORE UPDATE ON report_snapshots
        BEGIN
            SELECT RAISE(ABORT, 'Saved report snapshots cannot be modified');
        END
    """)
    conn.commit()
    conn.close()


def _ensure_column(cursor, table_name, column_name, column_definition):
    cursor.execute(f"PRAGMA table_info({table_name})")
    existing_columns = {row[1] for row in cursor.fetchall()}
    if column_name not in existing_columns:
        cursor.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_definition}")
