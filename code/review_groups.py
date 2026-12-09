"""Human equivalence decisions, scoped to a single quiz question."""
from database import get_connection


def _invalidate(conn, question_id):
    conn.execute('DELETE FROM scores WHERE participant_id IN '
                 '(SELECT p.id FROM participants p JOIN questions q ON q.quiz_run_id=p.quiz_run_id '
                 'WHERE q.id=?)', (question_id,))


def merge_answer_groups(question_id, source, target):
    """Flatten source and all its aliases into target, preserving response text."""
    if source == target:
        raise ValueError('Choose two different answer groups.')
    conn = get_connection()
    try:
        with conn:
            conn.execute('BEGIN IMMEDIATE')
            present = {r[0] for r in conn.execute(
                'SELECT DISTINCT normalized_response FROM effective_responses WHERE question_id=?',
                (question_id,))}
            if source not in present or target not in present:
                raise ValueError('Both answer groups must exist in this question. Refresh and try again.')
            aliases = {source, target} | {r[0] for r in conn.execute(
                'SELECT alias FROM answer_equivalences WHERE question_id=? AND target IN (?, ?)',
                (question_id, source, target))}
            keys = conn.execute('SELECT normalized_response, is_correct, review_notes FROM answer_key '
                                'WHERE question_id=?', (question_id,)).fetchall()
            keys = [r for r in keys if r[0] in aliases]
            statuses = {r[1] for r in keys}
            correct = next(iter(statuses)) if len(statuses) == 1 else None
            notes = list(dict.fromkeys(r[2] for r in keys if r[2]))
            conflict = len(statuses) > 1
            if conflict:
                notes.append('Equivalent groups had different review labels; review required.')
            conn.execute('UPDATE answer_equivalences SET target=? WHERE question_id=? AND target=?',
                         (target, question_id, source))
            conn.execute('INSERT INTO answer_equivalences(question_id, alias, target) VALUES (?, ?, ?)',
                         (question_id, source, target))
            conn.executemany('UPDATE answer_key SET is_correct=?, review_notes=? '
                             'WHERE question_id=? AND normalized_response=?',
                             [(correct, '\n'.join(notes), question_id, alias) for alias in aliases])
            _invalidate(conn, question_id)
            return conflict
    finally:
        conn.close()


def fetch_equivalent_answers(question_id, target):
    conn = get_connection()
    try:
        return [r[0] for r in conn.execute(
            'SELECT alias FROM answer_equivalences WHERE question_id=? AND target=? ORDER BY alias',
            (question_id, target))]
    finally:
        conn.close()


def separate_answer_group(question_id, target):
    """Undo this group's equivalences; split groups return to pending review."""
    conn = get_connection()
    try:
        with conn:
            aliases = [r[0] for r in conn.execute(
                'SELECT alias FROM answer_equivalences WHERE question_id=? AND target=?',
                (question_id, target))]
            if not aliases:
                raise ValueError('This group has no manually equivalent answers.')
            conn.execute('DELETE FROM answer_equivalences WHERE question_id=? AND target=?',
                         (question_id, target))
            conn.executemany('UPDATE answer_key SET is_correct=NULL WHERE question_id=? AND normalized_response=?',
                             [(question_id, alias) for alias in [target] + aliases])
            _invalidate(conn, question_id)
    finally:
        conn.close()
