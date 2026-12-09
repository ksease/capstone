"""Reapply current normalization rules to stored responses and answer keys."""

from database import get_connection
from normalization import normalize_response


def renormalize_existing_responses():
    conn = get_connection()
    cursor = conn.cursor()
    updated_count = 0
    try:
        cursor.execute("SELECT id, raw_response, normalized_response FROM responses")
        for response_id, raw_response, current_normalized in cursor.fetchall():
            new_normalized = normalize_response(raw_response)
            if new_normalized != current_normalized:
                cursor.execute(
                    "UPDATE responses SET normalized_response = ? WHERE id = ?",
                    (new_normalized, response_id),
                )
                updated_count += 1

        # Rebuild keys from their original text too: old normalization may have
        # discarded meaningful symbols. Merge collisions before updating keys.
        groups = {}
        for row in cursor.execute(
            "SELECT id, question_id, normalized_response, is_correct, "
            "canonical_response, review_notes FROM answer_key ORDER BY id"
        ).fetchall():
            key_id, question_id, normalized, correct, canonical, notes = row
            key = (question_id, normalize_response(canonical if canonical is not None else normalized))
            groups.setdefault(key, []).append(row)
        # Delete first to avoid unique-key collisions during key changes.
        cursor.execute("DELETE FROM answer_key")
        for (question_id, normalized), rows in groups.items():
            statuses = {row[3] for row in rows}
            correct = next(iter(statuses)) if len(statuses) == 1 else None
            notes = list(dict.fromkeys(row[5] for row in rows if row[5]))
            if len(statuses) > 1:
                notes.append("Normalization merged different review statuses; review required.")
            cursor.execute(
                "INSERT INTO answer_key "
                "(id, question_id, normalized_response, is_correct, canonical_response, review_notes) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (rows[0][0], question_id, normalized, correct, rows[0][4], "\n".join(notes)),
            )
        cursor.execute(
            "INSERT OR IGNORE INTO answer_key (question_id, normalized_response, canonical_response) "
            "SELECT question_id, normalized_response, MIN(raw_response) "
            "FROM responses GROUP BY question_id, normalized_response"
        )
        if updated_count:
            # Previously calculated counts no longer describe the normalized groups.
            cursor.execute("DELETE FROM scores")
        conn.commit()
        if updated_count:
            print(f"Renormalized {updated_count} existing response row(s).")
        return updated_count
    finally:
        conn.close()
