"""Validate response CSVs and store quiz records with their exact source file."""

import csv
import hashlib
import io
from pathlib import Path

from database import get_connection
from normalization import normalize_response


PARTICIPANT_COLUMNS = ("participant", "participant_name", "name", "student", "player", "initials_/_display_name")
EMAIL_COLUMNS = ("email", "email_address")
TIMESTAMP_COLUMNS = ("timestamp", "submitted_at", "submission_time", "time")
PERSONAL_COLUMNS = {"first_name", "last_name", "full_name", "phone", "phone_number",
                    "address", "mailing_address", "age", "date_of_birth", "dob",
                    "gender", "pronouns", "student_id", "id", "school", "department",
                    "organization", "consent", "zip_code", "postal_code"}


def inspect_csv(file_path):
    """Suggest roles for review; arbitrary headers can be mapped by the user."""
    fields, rows = _read_csv_rows(Path(file_path).read_bytes())
    _validate_structure(fields, rows)
    normalized = {_normalize_header(field): field for field in fields}
    player = _first_present(normalized, ("player", "initials_/_display_name") + PARTICIPANT_COLUMNS + ("full_name", "first_name"))
    email = _first_present(normalized, EMAIL_COLUMNS)
    timestamp = _first_present(normalized, TIMESTAMP_COLUMNS)
    metadata = set(PARTICIPANT_COLUMNS + EMAIL_COLUMNS + TIMESTAMP_COLUMNS) | PERSONAL_COLUMNS
    return fields, {"participant": player, "email": email, "timestamp": timestamp,
                    "questions": [field for field in fields if _normalize_header(field) not in metadata]}


def import_csv(file_path, quiz_name=None, column_mapping=None):
    """
    Import a CSV into quiz_runs, participants, questions, and responses.

    Expected Google Forms-style shape:
    - Timestamp
    - Player
    - one column per quiz question
    """
    file_path = Path(file_path)
    original_bytes = file_path.read_bytes()
    fieldnames, rows = _read_csv_rows(original_bytes)

    if column_mapping is None:
        _validate_google_forms_csv(fieldnames, rows)
    else:
        _validate_structure(fieldnames, rows)
        _validate_mapping(fieldnames, rows, column_mapping)

    quiz_name = quiz_name or file_path.stem
    normalized_fields = {_normalize_header(field): field for field in fieldnames}

    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("INSERT INTO quiz_runs (quiz_name) VALUES (?)", (quiz_name,))
        quiz_run_id = cursor.lastrowid
        cursor.execute(
            "INSERT INTO original_files (quiz_run_id, filename, sha256, content) VALUES (?, ?, ?, ?)",
            (quiz_run_id, file_path.name, hashlib.sha256(original_bytes).hexdigest(), original_bytes),
        )

        stats = {"quiz_run_id": quiz_run_id, "participants": 0, "questions": 0, "responses": 0}

        _import_wide_rows(cursor, quiz_run_id, rows, fieldnames, normalized_fields, stats, column_mapping)

        conn.commit()
        return stats
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _read_csv_rows(content):
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig"), newline=""))
    return reader.fieldnames or [], [dict(row) for row in reader]


def _validate_structure(fieldnames, rows):
    if not fieldnames:
        raise ValueError("CSV is missing a header row.")
    normalized = {_normalize_header(field): field for field in fieldnames}
    if len(normalized) != len(fieldnames):
        raise ValueError("CSV has duplicate column headers.")
    if any(not field.strip() for field in fieldnames):
        raise ValueError("Every column needs a header.")
    if not rows:
        raise ValueError("CSV has headers but no response rows to import.")
    for line, row in enumerate(rows, start=2):
        if None in row or any(value is None for value in row.values()):
            raise ValueError(f"CSV row {line} has a different number of cells than the headers.")


def _validate_mapping(fieldnames, rows, mapping):
    player = mapping.get("participant")
    questions = mapping.get("questions", [])
    if not player:
        raise ValueError("Choose a player/name column.")
    if not questions:
        raise ValueError("Select at least one quiz question column.")
    selected = [field for field in (player, mapping.get("email"), mapping.get("timestamp")) if field] + list(questions)
    if any(field not in fieldnames for field in selected):
        raise ValueError("A selected column is missing from the CSV.")
    if len(set(selected)) != len(selected):
        raise ValueError("Each column can have only one role. Unselect player, email, and timestamp columns from the questions.")
    for line, row in enumerate(rows, start=2):
        if not _clean_value(row.get(player)):
            raise ValueError(f"CSV row {line} has a blank player.")


def _validate_google_forms_csv(fieldnames, rows):
    _validate_structure(fieldnames, rows)
    normalized = {_normalize_header(field): field for field in fieldnames}
    player = _first_present(normalized, PARTICIPANT_COLUMNS)
    timestamp = _first_present(normalized, TIMESTAMP_COLUMNS)
    email = _first_present(normalized, EMAIL_COLUMNS)
    if not player or not timestamp:
        raise ValueError("CSV needs Timestamp and Player (or Initials / Display Name) columns.")
    for aliases in (PARTICIPANT_COLUMNS, TIMESTAMP_COLUMNS, EMAIL_COLUMNS):
        if sum(alias in normalized for alias in aliases) > 1:
            raise ValueError("CSV has ambiguous participant, timestamp, or email columns.")
    if not set(fieldnames) - {player, timestamp, email}:
        raise ValueError("CSV needs at least one question column.")
    if not rows:
        raise ValueError("CSV has headers but no response rows to import.")
    for line, row in enumerate(rows, start=2):
        if None in row or any(value is None for value in row.values()):
            raise ValueError(f"CSV row {line} has a different number of cells than the headers.")
        if not _clean_value(row.get(player)) or not _clean_value(row.get(timestamp)):
            raise ValueError(f"CSV row {line} has a blank player or timestamp.")


def _import_wide_rows(cursor, quiz_run_id, rows, fieldnames, normalized_fields, stats, mapping=None):
    participant_field = _first_present(normalized_fields, PARTICIPANT_COLUMNS)
    email_field = _first_present(normalized_fields, EMAIL_COLUMNS)
    timestamp_field = _first_present(normalized_fields, TIMESTAMP_COLUMNS)
    reserved_fields = {field for field in (participant_field, email_field, timestamp_field) if field}
    question_fields = [
        field for field in fieldnames if field not in reserved_fields and _clean_value(field)
    ]
    if mapping is not None:
        participant_field = mapping["participant"]
        email_field = mapping.get("email")
        timestamp_field = mapping.get("timestamp")
        question_fields = [field for field in fieldnames if field in mapping["questions"]]
    questions = {}

    for row_index, row in enumerate(rows, start=1):
        participant_name = _clean_value(row.get(participant_field)) or f"Participant {row_index}"
        email = _clean_value(row.get(email_field))
        submitted_at = _clean_value(row.get(timestamp_field))

        participant_id = _insert_participant(
            cursor, quiz_run_id, participant_name, email, submitted_at
        )
        stats["participants"] += 1

        for question_order, question_text in enumerate(question_fields, start=1):
            question_id = _get_or_create_question(
                cursor, quiz_run_id, question_text, question_order, questions, stats
            )
            _insert_response(cursor, participant_id, question_id, row.get(question_text), stats)


def _insert_participant(cursor, quiz_run_id, name, email, submitted_at):
    cursor.execute(
        """
        INSERT INTO participants (quiz_run_id, name, email, submitted_at)
        VALUES (?, ?, ?, ?)
        """,
        (quiz_run_id, name, email, submitted_at),
    )
    return cursor.lastrowid


def _get_or_create_question(cursor, quiz_run_id, question_text, question_order, cache, stats):
    cache_key = question_text
    if cache_key not in cache:
        cursor.execute(
            """
            INSERT INTO questions (quiz_run_id, question_text, question_order)
            VALUES (?, ?, ?)
            """,
            (quiz_run_id, question_text, question_order),
        )
        cache[cache_key] = cursor.lastrowid
        stats["questions"] += 1
    return cache[cache_key]


def _insert_response(cursor, participant_id, question_id, raw_response, stats):
    raw_response = "" if raw_response is None else str(raw_response)
    normalized_response = normalize_response(raw_response)
    cursor.execute(
        """
        INSERT INTO responses (participant_id, question_id, raw_response, normalized_response)
        VALUES (?, ?, ?, ?)
        """,
        (participant_id, question_id, raw_response, normalized_response),
    )
    cursor.execute(
        """INSERT OR IGNORE INTO answer_key
           (question_id, normalized_response, canonical_response)
           VALUES (?, ?, ?)""",
        (question_id, normalized_response, raw_response),
    )
    stats["responses"] += 1


def _first_present(normalized_fields, possible_names):
    for name in possible_names:
        field = normalized_fields.get(name)
        if field:
            return field
    return None


def _normalize_header(value):
    return (value or "").strip().lower().replace(" ", "_")


def _clean_value(value):
    if value is None:
        return ""
    return str(value).strip()
