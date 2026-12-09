"""Calculate frequency-based Anti-Match points and retrieve ordered totals."""

from contextlib import nullcontext

from database import get_connection


def grade_quiz(quiz_run_id, connection=None):
    """Replace scores atomically; pending answers default to correct."""
    conn = connection if connection is not None else get_connection()
    try:
        with (conn if connection is None else nullcontext()):
            size = conn.execute(
                "SELECT COUNT(*) FROM participants WHERE quiz_run_id = ?", (quiz_run_id,)
            ).fetchone()[0]
            if not size:
                raise ValueError("This quiz has no submissions.")
            rows = conn.execute("""
                SELECT r.participant_id, r.question_id, a.is_correct, COUNT(*) OVER (
                           PARTITION BY r.question_id, r.normalized_response)
                FROM effective_responses r
                JOIN participants p ON p.id = r.participant_id
                LEFT JOIN answer_key a ON a.question_id = r.question_id
                    AND a.normalized_response = r.normalized_response
                WHERE p.quiz_run_id = ?
            """, (quiz_run_id,)).fetchall()
            largest_correct = {}
            for _, question, correct, count in rows:
                if correct != 0:
                    largest_correct[question] = max(largest_correct.get(question, 0), count)
            conn.execute("DELETE FROM scores WHERE participant_id IN "
                         "(SELECT id FROM participants WHERE quiz_run_id = ?)", (quiz_run_id,))
            conn.executemany(
                "INSERT INTO scores (participant_id, question_id, score) VALUES (?, ?, ?)",
                [(player, question, largest_correct.get(question, 0) + count if correct == 0 else count)
                 for player, question, correct, count in rows],
            )
        return len(rows)
    finally:
        if connection is None:
            conn.close()


def fetch_score_rows():
    conn = get_connection()
    try:
        return conn.execute("""
            SELECT qr.quiz_name, p.id, p.name, p.submitted_at, COUNT(*), SUM(s.score)
            FROM scores s JOIN participants p ON p.id = s.participant_id
            JOIN quiz_runs qr ON qr.id = p.quiz_run_id
            GROUP BY p.id
            ORDER BY qr.id DESC, SUM(s.score), (
                SELECT COUNT(*) FROM effective_responses r
                LEFT JOIN answer_key a ON a.question_id=r.question_id
                    AND a.normalized_response=r.normalized_response
                WHERE r.participant_id=p.id AND (a.is_correct IS NULL OR a.is_correct=1)
                    AND (SELECT COUNT(*) FROM effective_responses other
                         WHERE other.question_id=r.question_id
                           AND other.normalized_response=r.normalized_response)=1
            ) DESC, p.id
        """).fetchall()
    finally:
        conn.close()
