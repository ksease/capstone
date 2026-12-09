"""Versioned report snapshots and matching HTML, CSV, and JSON outputs."""

import base64
import csv
import io
from datetime import datetime, timezone
from hashlib import sha256
from html import escape
import json
import unicodedata
from pathlib import Path

from database import get_connection
from grading import grade_quiz

RULES = {
    'version': 'anti-match-4',
    'normalization': 'Unicode NFKD + casefold; remove Mn marks; Pd dashes become spaces; remove punctuation except #; collapse whitespace',
    'unicode_version': unicodedata.unidata_version,
    'correct_and_pending': 'normalized answer frequency within the question',
    'incorrect': 'largest correct/pending group count + own group count',
    'all_incorrect_base': 0,
    'pending': 'scored as correct; standings remain provisional',
    'blank': 'treated as an answer group; incorrect only if explicitly marked',
    'submissions': 'each retained CSV row is a submission; suspected duplicates are manually removable',
    'equivalence': 'manual per-question alias groups combine frequencies; conflicting labels reset to pending',
    'ranking': 'ascending totals, then descending singleton count; shared competition ranks if both match; ID only orders remaining ties',
    'singletons': 'correct/pending normalized answer groups with exactly one submission; cumulative through each stage',
    'top_10': 'ranks 1 through 10, including ties at the cutoff',
    'answer_sort': 'alphabetical by casefolded normalized answer; blanks first',
    'identity': 'participant label copied from the imported Participant field; submission ID disambiguates repeated labels; emails omitted',
}


def _rank(rows):
    ordered = sorted(rows, key=lambda row: (row['total'], -row.get('singletons', 0), row['participant']))
    previous, rank = None, 0
    result = []
    for position, row in enumerate(ordered, 1):
        key = (row['total'], row.get('singletons', 0))
        if key != previous:
            rank = position
        previous = key
        result.append(dict(row, rank=rank))
    return result


def create_report_snapshot(quiz_run_id, quiz_name):
    """Capture decisions, inputs and refreshed scores in one write transaction."""
    conn = get_connection()
    try:
        with conn:
            conn.execute('BEGIN IMMEDIATE')
            grade_quiz(quiz_run_id, connection=conn)
            player_rows = conn.execute(
                'SELECT id, name FROM participants WHERE quiz_run_id=? ORDER BY id', (quiz_run_id,)).fetchall()
            players = [row[0] for row in player_rows]
            labels = {player: label for player, label in player_rows}
            questions = [dict(id=q, order=order, text=text) for q, order, text in conn.execute(
                'SELECT id, question_order, question_text FROM questions '
                'WHERE quiz_run_id=? ORDER BY question_order, id', (quiz_run_id,))]
            responses = [dict(participant=player, question_id=question,
                              original=raw, normalized=normalized, base_normalized=base_normalized, score=score)
                         for player, question, raw, normalized, base_normalized, score in conn.execute('''
                SELECT r.participant_id, r.question_id, r.raw_response, r.normalized_response, r.base_normalized_response, s.score
                FROM effective_responses r JOIN participants p ON p.id=r.participant_id
                JOIN scores s ON s.participant_id=r.participant_id AND s.question_id=r.question_id
                WHERE p.quiz_run_id=? ORDER BY p.id, r.question_id
            ''', (quiz_run_id,))]
            decisions = [dict(question_id=q, answer=answer, label=label, notes=notes,
                              canonical=canonical) for q, answer, label, notes, canonical in conn.execute('''
                SELECT a.question_id, a.normalized_response, a.review_status, a.review_notes,
                       a.canonical_response FROM answer_key a JOIN questions q ON q.id=a.question_id
                WHERE q.quiz_run_id=? ORDER BY a.question_id, a.normalized_response
            ''', (quiz_run_id,))]
            equivalences = [dict(question_id=q, alias=alias, target=target)
                            for q, alias, target in conn.execute(
                                'SELECT e.question_id, e.alias, e.target FROM answer_equivalences e '
                                'JOIN questions q ON q.id=e.question_id WHERE q.quiz_run_id=? '
                                'ORDER BY e.question_id, e.alias', (quiz_run_id,))]
            source = conn.execute('SELECT sha256 FROM original_files WHERE quiz_run_id=?',
                                  (quiz_run_id,)).fetchone()
            decision_map = {(d['question_id'], d['answer']): d for d in decisions}
            by_player = {alias: {} for alias in players}
            stats = []
            for question in questions:
                groups = {}
                for response in responses:
                    if response['question_id'] != question['id']:
                        continue
                    by_player[response['participant']][question['id']] = response['score']
                    group = groups.setdefault(response['normalized'], dict(
                        question_id=question['id'], order=question['order'], question=question['text'],
                        answer=response['normalized'], count=0,
                        label=decision_map.get((question['id'], response['normalized']), {}).get('label', 'pending'),
                        points=response['score']))
                    group['count'] += 1
                stats.extend(sorted(groups.values(), key=lambda group: (group['answer'].casefold(), group['answer'])))
            singleton_groups = {(group['question_id'], group['answer']) for group in stats
                                if group['count'] == 1 and group['label'] != 'incorrect'}
            singleton_questions = {alias: set() for alias in players}
            for response in responses:
                if (response['question_id'], response['normalized']) in singleton_groups:
                    singleton_questions[response['participant']].add(response['question_id'])
            breakdown = [dict(participant=alias, scores=[scores.get(q['id']) for q in questions],
                              total=sum(scores.values()), singletons=len(singleton_questions[alias]))
                         for alias, scores in by_player.items()]
            leaderboard = _rank([dict(participant=row['participant'], total=row['total'], singletons=row['singletons']) for row in breakdown])
            running = []
            for index, question in enumerate(questions):
                standings = _rank([dict(participant=row['participant'],
                                        total=sum(value or 0 for value in row['scores'][:index + 1]),
                                        singletons=len(singleton_questions[row['participant']] &
                                                       {q['id'] for q in questions[:index + 1]}))
                                   for row in breakdown])
                running.append(dict(question_id=question['id'], order=question['order'],
                                    question=question['text'],
                                    leaders=[row for row in standings if row['rank'] <= 10]))
            # Compute by submission ID so repeated acronyms never collapse players.
            for row in responses + breakdown + leaderboard + [r for stage in running for r in stage['leaders']]:
                player = row['participant']
                row['submission_id'] = player
                row['participant'] = labels[player]
            payload = dict(schema_version=2, quiz_run_id=quiz_run_id, quiz_name=quiz_name,
                           created_at=datetime.now(timezone.utc).isoformat(), rules=dict(RULES),
                           source_sha256=source[0] if source else None,
                           provisional=any(group['label'] == 'pending' for group in stats),
                           participants=[dict(submission_id=player, participant=label) for player, label in player_rows],
                           questions=questions, decisions=decisions, equivalences=equivalences, responses=responses,
                           leaderboard=leaderboard, breakdown=breakdown, statistics=stats, running=running)
            encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True)
            digest = sha256(encoded.encode('utf-8')).hexdigest()
            cursor = conn.execute('INSERT INTO report_snapshots '
                                  '(quiz_run_id, created_at, rules_version, payload_json, sha256) '
                                  'VALUES (?, ?, ?, ?, ?)',
                                  (quiz_run_id, payload['created_at'], RULES['version'], encoded, digest))
            return dict(snapshot_id=cursor.lastrowid, sha256=digest, payload=payload)
    finally:
        conn.close()


def list_report_snapshots(quiz_run_id):
    conn = get_connection()
    try:
        return conn.execute('SELECT id, created_at, rules_version FROM report_snapshots '
                            'WHERE quiz_run_id=? ORDER BY id DESC', (quiz_run_id,)).fetchall()
    finally:
        conn.close()


def load_report_snapshot(snapshot_id):
    """Retrieve saved evidence without regrading or consulting current decisions."""
    conn = get_connection()
    try:
        row = conn.execute('SELECT payload_json, sha256 FROM report_snapshots WHERE id=?',
                           (snapshot_id,)).fetchone()
        if row is None:
            raise ValueError('Report snapshot not found.')
        if sha256(row[0].encode('utf-8')).hexdigest() != row[1]:
            raise ValueError('Report snapshot checksum does not match.')
        return dict(snapshot_id=snapshot_id, sha256=row[1], payload=json.loads(row[0]))
    finally:
        conn.close()


def _html(snapshot):
    data = snapshot['payload']
    parts = ['<!doctype html><html lang="en"><head><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             '<title>Anti-Match Report</title><style>body{font:14px system-ui;color:#24282c;max-width:1200px;margin:24px auto;padding:16px} '
             'table{border-collapse:collapse;width:100%;margin:12px 0 24px}td,th{border-bottom:1px solid #ddd;padding:8px;text-align:left;vertical-align:top;white-space:pre-wrap;overflow-wrap:anywhere} '
             'th{background:#eee}nav a{margin-right:16px;color:#466b72} .scroll{overflow-x:auto}h2{break-after:avoid} '
             '@media print{nav,#downloads{display:none}.scroll{overflow:visible}table{font-size:10px}}</style></head><body>',
             '<h1>' + escape(data['quiz_name']) + '</h1>',
             f'<p>Snapshot #{snapshot["snapshot_id"]} | Quiz #{data["quiz_run_id"]} | {escape(data["created_at"])} (UTC)</p>',
             '<p><strong>' + ('Provisional: unreviewed answers remain.' if data['provisional'] else 'All submitted answer groups reviewed.') + '</strong> Lower totals win.</p>',
             '<nav><a href="#leaderboard">Leaderboard</a><a href="#breakdown">Score breakdown</a>'
             '<a href="#statistics">Question statistics</a><a href="#running">Running Top 10</a>'
             '<a href="#rules">Rules &amp; decisions</a><a href="#downloads">Optional downloads</a></nav>']

    def table(headers, rows):
        parts.append('<div class="scroll"><table><thead><tr>' + ''.join('<th scope="col">' + escape(str(h)) + '</th>' for h in headers) + '</tr></thead><tbody>')
        for row in rows:
            parts.append('<tr>' + ''.join('<td>' + escape('' if value is None else str(value)) + '</td>' for value in row) + '</tr>')
        parts.append('</tbody></table></div>')

    parts.append('<h2 id="leaderboard">Final leaderboard</h2>')
    table(['Rank', 'Participant', 'Submission ID', 'Total score', 'Single-response answers'], [(r['rank'], r['participant'], r.get('submission_id', ''), r['total'], r.get('singletons', '')) for r in data['leaderboard']])
    parts.append('<h2 id="breakdown">Detailed score breakdown</h2>')
    table(['Participant', 'Submission ID'] + [f'Q{q["order"]}' for q in data['questions']] + ['Total'],
          [(r['participant'], r.get('submission_id', ''), *r['scores'], r['total']) for r in data['breakdown']])
    parts.append('<h2 id="statistics">Per-question statistics (alphabetical)</h2>')
    for question in data['questions']:
        parts.append(f'<h3>Q{question["order"]}. {escape(question["text"])}</h3>')
        table(['Normalized answer', 'Count', 'Review', 'Points per player'],
              [(r['answer'] or '(blank)', r['count'], r['label'], r['points']) for r in data['statistics'] if r['question_id'] == question['id']])
    parts.append('<h2 id="running">Top 10 after each question</h2><p>Cumulative scores; ties at rank 10 are included.</p>')
    for stage in data['running']:
        parts.append(f'<h3>After Q{stage["order"]}: {escape(stage["question"])}</h3>')
        table(['Rank', 'Participant', 'Submission ID', 'Cumulative score', 'Single-response answers'], [(r['rank'], r['participant'], r.get('submission_id', ''), r['total'], r.get('singletons', '')) for r in stage['leaders']])
    parts.append('<h2 id="rules">Rules &amp; grader decisions</h2>')
    table(['Rule', 'Value'], data['rules'].items())
    table(['Question ID', 'Normalized answer', 'Label', 'Review notes'],
          [(r['question_id'], r['answer'] or '(blank)', r['label'], r['notes']) for r in data['decisions']])
    if data.get('equivalences'):
        parts.append('<h3>Equivalent answer groups</h3>')
        table(['Question ID', 'Normalized answer', 'Counted as'],
              [(r['question_id'], r['alias'], r['target']) for r in data['equivalences']])
    parts.append('<p>Participant labels match the imported acronyms/display names. Submission IDs distinguish repeated labels. Emails are omitted.</p>')
    parts.append('<p>Saved snapshot checksum (SHA-256): ' + snapshot['sha256'] + '</p>')
    parts.append('<section id="downloads"><h2>Optional downloads</h2>'
                 '<p>The complete report is above. Download individual CSVs or the full JSON snapshot only if needed. '
                 'These downloads are embedded in this file and work offline.</p><ul>')
    for label, filename, mime, content in _downloads(snapshot):
        encoded = base64.b64encode(content).decode('ascii')
        parts.append(f'<li><a download="{escape(filename, quote=True)}" href="data:{mime};base64,{encoded}">{escape(label)}</a></li>')
    parts.append('</ul></section></body></html>')
    return '\n'.join(parts)


def _csv(headers, rows):
    # Keep user-provided strings as text when opening the CSV in a spreadsheet.
    def cell(value):
        if isinstance(value, str) and value.lstrip().startswith(('=', '+', '-', '@')):
            return "'" + value
        return value
    stream = io.StringIO(newline='')
    writer = csv.writer(stream)
    writer.writerow(headers)
    writer.writerows([[cell(value) for value in row] for row in rows])
    return (chr(0xfeff) + stream.getvalue()).encode('utf-8')


def _downloads(snapshot):
    """Prepare optional in-memory downloads without creating companion files."""
    data = snapshot['payload']
    prefix = f'antimatch-quiz-{data["quiz_run_id"]}-snapshot-{snapshot["snapshot_id"]}'
    downloads = []
    labels = {'leaderboard': 'Final leaderboard (CSV)', 'breakdown': 'Scores by question and total (CSV)',
              'statistics': 'Alphabetical question statistics (CSV)', 'running': 'Running Top 10 (CSV)',
              'decisions': 'Grader decisions and equivalences (CSV)', 'rules': 'Scoring rules (CSV)'}

    def add(name, headers, rows):
        downloads.append((labels[name], f'{prefix}-{name}.csv', 'text/csv;charset=utf-8', _csv(headers, rows)))

    add('leaderboard', ['Rank', 'Participant', 'Submission ID', 'Total score', 'Single-response answers'],
         [(r['rank'], r['participant'], r.get('submission_id', ''), r['total'], r.get('singletons', '')) for r in data['leaderboard']])
    add('breakdown', ['Participant', 'Submission ID'] + [f'Q{q["order"]}' for q in data['questions']] + ['Total'],
         [(r['participant'], r.get('submission_id', ''), *r['scores'], r['total']) for r in data['breakdown']])
    add('statistics', ['Question order', 'Question', 'Normalized answer', 'Count', 'Label', 'Points per player'],
         [(r['order'], r['question'], r['answer'], r['count'], r['label'], r['points']) for r in data['statistics']])
    add('running', ['After question', 'Question', 'Rank', 'Participant', 'Submission ID', 'Cumulative score', 'Single-response answers'],
         [(stage['order'], stage['question'], r['rank'], r['participant'], r.get('submission_id', ''), r['total'], r.get('singletons', '')) for stage in data['running'] for r in stage['leaders']])
    add('decisions', ['Question ID', 'Normalized answer', 'Label', 'Review notes', 'Canonical answer', 'Counted as'],
         [(r['question_id'], r['answer'], r['label'], r['notes'], r['canonical'],
           next((e['target'] for e in data.get('equivalences', []) if e['question_id']==r['question_id'] and e['alias']==r['answer']), r['answer']))
          for r in data['decisions']])
    add('rules', ['Rule', 'Value'], data['rules'].items())
    downloads.append(('Full evidence snapshot (JSON)', f'{prefix}.json', 'application/json;charset=utf-8',
                      json.dumps(snapshot, indent=2, ensure_ascii=False).encode('utf-8')))
    return downloads


def export_report_snapshot(snapshot_id, destination):
    """Write one complete HTML report, including optional embedded downloads."""
    path = Path(destination)
    if path.suffix.lower() != '.html':
        raise ValueError('Choose an .html report filename.')
    snapshot = load_report_snapshot(snapshot_id)
    path.write_text(_html(snapshot), encoding='utf-8')
    return dict(snapshot_id=snapshot_id, paths={'html': path})


def generate_report(quiz_run_id, quiz_name, destination):
    if Path(destination).suffix.lower() != '.html':
        raise ValueError('Choose an .html report filename.')
    snapshot = create_report_snapshot(quiz_run_id, quiz_name)
    return export_report_snapshot(snapshot['snapshot_id'], destination)
