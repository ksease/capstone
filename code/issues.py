"""Duplicate-submission review and a persistent application error log."""
from collections import defaultdict
import json
import sqlite3
import sys

from database import get_connection


def duplicate_submissions(connection=None):
    """Flag name and email matches independently; return each submission once."""
    conn = connection if connection is not None else get_connection()
    try:
        groups = defaultdict(list)
        rows = []
        for pid, run, quiz, name, email, timestamp in conn.execute("""
            SELECT p.id, p.quiz_run_id, q.quiz_name, p.name, p.email, p.submitted_at
            FROM participants p JOIN quiz_runs q ON q.id=p.quiz_run_id
            ORDER BY p.quiz_run_id DESC, p.id
        """):
            row = dict(id=pid, run_id=run, quiz=quiz, name=name, email=email,
                       timestamp=timestamp, matches=[], different_emails=False)
            rows.append(row)
            identities = {'email': (email or '').strip().casefold(),
                          'name': ' '.join((name or '').casefold().split())}
            for basis, identity in identities.items():
                if identity:
                    groups[(run, basis, identity)].append(row)
        for (_, basis, identity), members in groups.items():
            if len(members) < 2:
                continue
            emails = {(member['email'] or '').strip().casefold() for member in members} - {''}
            for member in members:
                member['matches'].append(dict(basis=basis, identity=identity,
                                              peer_ids=[peer['id'] for peer in members if peer['id'] != member['id']]))
                if basis == 'name' and len(emails) > 1:
                    member['different_emails'] = True
        flagged = []
        for row in rows:
            if row['matches']:
                row['basis'] = ' + '.join(match['basis'] for match in row['matches'])
                row['identity'] = '; '.join(f'{match["basis"]}: {match["identity"]}' for match in row['matches'])
                flagged.append(row)
        return flagged
    finally:
        if connection is None:
            conn.close()


def record_error(category, message, details=''):
    """Keep the original failure visible even if logging itself is unavailable."""
    try:
        conn = get_connection()
        try:
            with conn:
                cursor = conn.execute('INSERT INTO app_errors(category, message, details) VALUES (?, ?, ?)',
                                      (category, str(message), str(details)))
                return cursor.lastrowid
        finally:
            conn.close()
    except sqlite3.Error:
        print(f'{category}: {message}', file=sys.stderr)
        return None


def fetch_errors(include_resolved=False):
    conn = get_connection()
    try:
        return conn.execute('SELECT id, created_at, category, message, details, resolved FROM app_errors '
                            + ('' if include_resolved else 'WHERE resolved=0 ')
                            + 'ORDER BY id DESC').fetchall()
    finally:
        conn.close()


def resolve_error(error_id):
    conn = get_connection()
    try:
        with conn:
            conn.execute('UPDATE app_errors SET resolved=1 WHERE id=?', (error_id,))
    finally:
        conn.close()


def submission_details(participant_id):
    conn = get_connection()
    try:
        return conn.execute('SELECT q.question_order, q.question_text, r.normalized_response '
                            'FROM effective_responses r JOIN questions q ON q.id=r.question_id '
                            'WHERE r.participant_id=? ORDER BY q.question_order', (participant_id,)).fetchall()
    finally:
        conn.close()


def remove_duplicate_submission(participant_id):
    """Remove exactly one still-duplicated submission and keep an audit record."""
    conn = get_connection()
    try:
        with conn:
            conn.execute('BEGIN IMMEDIATE')
            candidate = next((row for row in duplicate_submissions(conn) if row['id'] == participant_id), None)
            if candidate is None:
                raise ValueError('This submission is no longer a duplicate. Refresh the list.')
            responses = conn.execute('SELECT question_id, raw_response, normalized_response '
                                     'FROM responses WHERE participant_id=?', (participant_id,)).fetchall()
            conn.execute('INSERT INTO app_errors(category, message, details, resolved) VALUES (?, ?, ?, 1)',
                         ('Duplicate removed', f'Removed submission #{participant_id} from {candidate["quiz"]}',
                          json.dumps(dict(submission=candidate, responses=responses), ensure_ascii=False)))
            conn.execute('DELETE FROM scores WHERE participant_id IN '
                         '(SELECT id FROM participants WHERE quiz_run_id=?)', (candidate['run_id'],))
            conn.execute('DELETE FROM responses WHERE participant_id=?', (participant_id,))
            conn.execute('DELETE FROM participants WHERE id=?', (participant_id,))
    finally:
        conn.close()


def show_error(title, message, details='', **options):
    import traceback
    from tkinter import messagebox
    record_error(title, message, str(details) + "\n" + traceback.format_exc())
    import tkinter as tk
    parent = options.get('parent') or tk._default_root
    if parent is not None:
        parent._root().event_generate('<<IssuesChanged>>', when='tail')
    return messagebox.showerror(title, message, **options)
