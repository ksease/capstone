"""Read quiz data for display and save answer-group review decisions."""

from datetime import datetime

from database import get_connection


def fetch_quiz_runs():
    """List quizzes newest first, including archived-file availability."""
    conn = get_connection()
    try:
        return conn.execute("""
            SELECT q.id, q.quiz_name, q.created_at, f.filename
            FROM quiz_runs q LEFT JOIN original_files f ON f.quiz_run_id = q.id
            ORDER BY q.id DESC
        """).fetchall()
    finally:
        conn.close()


def fetch_original_file(quiz_run_id):
    """Return the archived filename and exact CSV bytes, or None for older runs."""
    conn = get_connection()
    try:
        return conn.execute(
            "SELECT filename, content FROM original_files WHERE quiz_run_id = ?",
            (quiz_run_id,),
        ).fetchone()
    finally:
        conn.close()


def review_answer_at_index(index, correct):
    """Classify the selected Answer Counts row and invalidate its quiz's scores."""
    conn = get_connection()
    try:
        # Match the ordering in fetch_question_rows, using stable database IDs.
        groups = conn.execute("""
            SELECT q.id, r.normalized_response, q.quiz_run_id
            FROM effective_responses r JOIN questions q ON q.id = r.question_id
            GROUP BY q.quiz_run_id, q.id, r.normalized_response
            ORDER BY q.quiz_run_id DESC, q.question_order,
                     COUNT(*) DESC, r.normalized_response
        """).fetchall()
        question, answer, run = groups[index]
        with conn:
            conn.execute(
                "UPDATE answer_key SET is_correct = ? "
                "WHERE question_id = ? AND (normalized_response = ? OR normalized_response IN "
                "(SELECT alias FROM answer_equivalences WHERE question_id=? AND target=?))",
                (correct, question, answer, question, answer),
            )
            conn.execute(
                "DELETE FROM scores WHERE participant_id IN "
                "(SELECT id FROM participants WHERE quiz_run_id = ?)",
                (run,),
            )
    finally:
        conn.close()


def database_snapshot():
    conn = get_connection()
    lines = [f"Anti-Match Database Snapshot ({datetime.now():%Y-%m-%d %H:%M:%S})",
             "Answer pools: pending = not reviewed; correct / incorrect = reviewed.",
             ""]
    try:
        for table in ("quiz_runs", "original_files", "participants", "questions",
                      "responses", "answer_key", "answer_equivalences", "scores", "report_snapshots", "app_errors"):
            columns = "quiz_run_id, filename, imported_at, sha256, length(content) AS bytes" if table == "original_files" else "*"
            cursor = conn.execute(f"SELECT {columns} FROM {table}")
            rows = cursor.fetchall()
            lines.append(f"{table}: {len(rows)} row(s)")
            names = [column[0] for column in cursor.description]
            for row in rows:
                lines.append(" | ".join(f"{key}={value!r}" for key, value in zip(names, row)))
            if not rows:
                lines.append("(empty)")
            lines.append("")
        return "\n".join(lines)
    finally:
        conn.close()


def fetch_review_questions(quiz_run_id):
    conn = get_connection()
    try:
        return conn.execute(
            'SELECT id, question_order, question_text FROM questions '
            'WHERE quiz_run_id = ? ORDER BY question_order, id', (quiz_run_id,)
        ).fetchall()
    finally:
        conn.close()


def fetch_review_groups(question_id):
    conn = get_connection()
    try:
        return conn.execute('''
            SELECT r.normalized_response, COUNT(*), COALESCE(a.review_status, 'pending')
            FROM effective_responses r LEFT JOIN answer_key a ON a.question_id = r.question_id
                AND a.normalized_response = r.normalized_response
            WHERE r.question_id = ? GROUP BY r.normalized_response
            ORDER BY COUNT(*) DESC, r.normalized_response
        ''', (question_id,)).fetchall()
    finally:
        conn.close()


def review_answer(question_id, answer, correct):
    conn = get_connection()
    try:
        with conn:
            conn.execute('UPDATE answer_key SET is_correct = ? '
                         'WHERE question_id = ? AND (normalized_response = ? OR normalized_response IN '
                         '(SELECT alias FROM answer_equivalences WHERE question_id=? AND target=?))',
                         (correct, question_id, answer, question_id, answer))
            conn.execute('DELETE FROM scores WHERE participant_id IN '
                         '(SELECT id FROM participants WHERE quiz_run_id = '
                         '(SELECT quiz_run_id FROM questions WHERE id = ?))', (question_id,))
    finally:
        conn.close()


def print_database_snapshot():
    print(database_snapshot())


def fetch_response_rows():
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            SELECT
                qr.quiz_name,
                p.submitted_at,
                p.name,
                p.email,
                q.question_order,
                q.question_text,
                r.raw_response,
                r.normalized_response
            FROM responses r
            JOIN participants p ON p.id = r.participant_id
            JOIN questions q ON q.id = r.question_id
            JOIN quiz_runs qr ON qr.id = p.quiz_run_id
            ORDER BY qr.id DESC, p.id, q.question_order
            """
        )
        return cursor.fetchall()
    finally:
        conn.close()


def fetch_question_rows():
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            SELECT
                qr.quiz_name,
                q.question_order,
                q.question_text,
                CASE
                    WHEN r.normalized_response = '' THEN '(blank)'
                    ELSE r.normalized_response
                END,
                COUNT(*),
                (SELECT GROUP_CONCAT(name, ', ') FROM (
                    SELECT p2.name FROM effective_responses r2
                    JOIN participants p2 ON p2.id = r2.participant_id
                    WHERE r2.question_id = q.id
                        AND r2.normalized_response = r.normalized_response
                    ORDER BY p2.name COLLATE NOCASE, p2.id
                )),
                COALESCE(a.review_status, 'pending')
            FROM effective_responses r
            JOIN participants p ON p.id = r.participant_id
            JOIN questions q ON q.id = r.question_id
            JOIN quiz_runs qr ON qr.id = p.quiz_run_id
            LEFT JOIN answer_key a ON a.question_id = q.id
                AND a.normalized_response = r.normalized_response
            GROUP BY qr.id, q.id, r.normalized_response
            ORDER BY qr.id DESC, q.question_order, COUNT(*) DESC, r.normalized_response
            """
        )
        return cursor.fetchall()
    finally:
        conn.close()
