"""Secondary windows for database snapshots, original files, and grading."""

import os
import webbrowser
from pathlib import Path
import tempfile
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from grading import grade_quiz
from quiz_queries import database_snapshot, fetch_original_file, fetch_quiz_runs
from quiz_queries import fetch_review_questions, fetch_review_groups, review_answer
from issues import show_error
from review_groups import merge_answer_groups, separate_answer_group, fetch_equivalent_answers
from reporting import generate_report, export_report_snapshot, list_report_snapshots


def choose_quiz_action(parent, title, action):
    runs = fetch_quiz_runs()
    if not runs:
        messagebox.showinfo(title, 'Import a quiz first.', parent=parent)
        return
    window = tk.Toplevel(parent)
    window.title(title)
    selection = ttk.Combobox(window, state='readonly', width=70,
                             values=[f'#{r[0]} | {r[1]}' for r in runs])
    selection.pack(padx=12, pady=12)
    selection.current(0)

    def proceed():
        run = runs[selection.current()]
        window.destroy()
        action(run)

    ttk.Button(window, text='Continue', command=proceed).pack(pady=12)


def show_question_review(parent, run, on_changed):
    questions = fetch_review_questions(run[0])
    if not questions:
        messagebox.showinfo('Review Questions', 'This quiz has no questions.', parent=parent)
        return
    window = tk.Toplevel(parent)
    window.title(f'Review Questions — {run[1]}')
    window.geometry('800x600')
    window.minsize(700, 540)
    heading = ttk.Label(window, wraplength=700)
    heading.pack(fill='x', padx=16, pady=16)
    guidance = ttk.Label(window, wraplength=740, text='Select an answer, then mark it Correct, Incorrect, or Pending.')
    guidance.pack(fill='x', padx=16)
    table = ttk.Treeview(window, columns=('Answer', 'Count', 'Review'), show='headings', selectmode='browse')
    for column in ('Answer', 'Count', 'Review'):
        table.heading(column, text=column)
        table.column(column, width=400 if column == 'Answer' else 100)
    table.pack(fill='both', expand=True, padx=16, pady=12)
    scroll = ttk.Scrollbar(table, orient='vertical', command=table.yview)
    scroll.pack(side='right', fill='y')
    table.configure(yscrollcommand=scroll.set)
    membership = ttk.Label(window, wraplength=740, style='Muted.TLabel')
    membership.pack(fill='x', padx=16)
    position = 0
    groups = []
    linking = False
    first_answer = None

    def render(selected=0):
        nonlocal groups
        question, order, text = questions[position]
        heading.configure(text=f'Question {position + 1} of {len(questions)} · {order}. {text}')
        groups = fetch_review_groups(question)
        table.delete(*table.get_children())
        for index, (answer, count, status) in enumerate(groups):
            table.insert('', 'end', iid=str(index), values=(answer or '(blank)', count, status))
        if groups:
            item = str(min(selected, len(groups) - 1))
            table.selection_set(item)
            table.see(item)
        previous.configure(state='normal' if position else 'disabled')
        following.configure(state='normal' if position < len(questions) - 1 else 'disabled')

    def mark(value):
        if linking:
            guidance.configure(text='Select two groups to link, or cancel equivalence first.')
            return
        if not table.selection():
            return
        index = int(table.selection()[0])
        try:
            review_answer(questions[position][0], groups[index][0], value)
        except Exception as error:
            show_error('Review failed', str(error), parent=window)
            return
        render(index + 1)
        on_changed()

    def move(delta):
        nonlocal position
        cancel_link()
        position += delta
        render()

    def cancel_link():
        nonlocal linking, first_answer
        linking, first_answer = False, None
        equivalent_button.configure(text='Mark equivalent')
        guidance.configure(text='Select an answer, then mark it Correct, Incorrect, or Pending.')

    def begin_link():
        nonlocal linking, first_answer
        if linking:
            cancel_link()
            return
        if len(groups) < 2:
            guidance.configure(text='At least two answer groups are needed to mark equivalence.')
            return
        linking, first_answer = True, None
        table.selection_remove(*table.selection())
        equivalent_button.configure(text='Cancel equivalence')
        guidance.configure(text='Select the FIRST answer group, then select the group it should count as.')
        table.focus_set()

    def selected(event=None):
        nonlocal first_answer
        if not table.selection():
            return
        index = int(table.selection()[0])
        if index >= len(groups):
            return
        answer = groups[index][0]
        aliases = fetch_equivalent_answers(questions[position][0], answer)
        membership.configure(text='Equivalent answers counted here: ' + ', '.join(a or '(blank)' for a in aliases) if aliases else '')
        separate_button.configure(state='normal' if aliases else 'disabled')
        if not linking:
            return
        if first_answer is None:
            first_answer = answer
            guidance.configure(text=f'First: {answer or "(blank)"}. Now select the SECOND group to count it as.')
            return
        if first_answer == answer:
            return
        source = first_answer
        cancel_link()
        if not messagebox.askyesno('Mark answers equivalent?',
                f'Count "{source or "(blank)"}" as "{answer or "(blank)"}" for this question?\n\n'
                'Their counts will combine. Conflicting review labels return to Pending. '
                'You can separate the group again later.', parent=window):
            return
        try:
            conflict = merge_answer_groups(questions[position][0], source, answer)
        except Exception as error:
            show_error('Equivalence failed', str(error), parent=window)
            return
        render()
        on_changed()
        guidance.configure(text='Groups combined. ' + ('Labels conflicted; mark the merged group again.' if conflict else 'Grade again to refresh scores.'))

    def separate():
        if linking or not table.selection():
            return
        answer = groups[int(table.selection()[0])][0]
        if not messagebox.askyesno('Separate equivalent answers?',
                'Separate all manually linked answers in this group? Each returns to Pending and must be reviewed again.', parent=window):
            return
        try:
            separate_answer_group(questions[position][0], answer)
        except Exception as error:
            show_error('Separate failed', str(error), parent=window)
            return
        render()
        on_changed()
        guidance.configure(text='Equivalent groups separated and returned to Pending. Grade again after review.')

    table.bind('<<TreeviewSelect>>', selected)
    controls = ttk.Frame(window)
    controls.pack(pady=8)
    for label, value in (('Correct', 1), ('Incorrect', 0), ('Pending', None)):
        ttk.Button(controls, text=label, command=lambda v=value: mark(v)).pack(side='left', padx=4)
    equivalent_button = ttk.Button(controls, text='Mark equivalent', command=begin_link)
    equivalent_button.pack(side='left', padx=4)
    separate_button = ttk.Button(controls, text='Separate group', command=separate, state='disabled')
    separate_button.pack(side='left', padx=4)
    navigation = ttk.Frame(window)
    navigation.pack(pady=12)
    previous = ttk.Button(navigation, text='Previous Question', command=lambda: move(-1))
    previous.pack(side='left', padx=4)
    following = ttk.Button(navigation, text='Next Question', command=lambda: move(1))
    following.pack(side='left', padx=4)
    ttk.Button(navigation, text='Done', command=window.destroy).pack(side='left', padx=4)
    render()


def export_quiz_report(parent, run, on_exported):
    window = tk.Toplevel(parent)
    window.title(f'Reports - {run[1]}')
    window.geometry('700x320')
    window.minsize(600, 300)
    content = ttk.Frame(window, padding=16)
    content.pack(fill='both', expand=True)
    ttk.Label(content, text='Export a new report or reproduce a saved grading run.').pack(anchor='w', pady=(0, 12))
    snapshots = list_report_snapshots(run[0])
    options = ['New snapshot using current review decisions'] + [
        f'Snapshot #{r[0]} | {r[1]} | {r[2]}' for r in snapshots]
    selection = ttk.Combobox(content, values=options, state='readonly')
    selection.pack(fill='x')
    selection.current(0)
    ttk.Label(content, wraplength=650, text=(
        'Save one complete HTML report with the leaderboard, score breakdown, question statistics, '
        'running Top 10, rules, and decisions. Optional CSV and JSON downloads are at the end '
        'of the report. Saved snapshots retain their original decisions and results.')).pack(fill='x', pady=16)
    feedback = ttk.Label(content, wraplength=650)
    feedback.pack(fill='x', pady=(0, 8))
    buttons = ttk.Frame(content)
    buttons.pack(side='bottom', fill='x')
    open_button = ttk.Button(buttons, text='Open HTML report', state='disabled')
    open_button.pack(side='left', padx=(0, 8))

    def export():
        destination = filedialog.asksaveasfilename(parent=window, title='Save Quiz Report',
            initialfile=f'antimatch-quiz-{run[0]}-report.html', defaultextension='.html',
            filetypes=(('HTML report', '*.html'),))
        if not destination:
            return
        feedback.configure(text='Generating report...')
        window.update_idletasks()
        try:
            if selection.current() == 0:
                result = generate_report(run[0], run[1], destination)
                on_exported()
                updated = list_report_snapshots(run[0])
                snapshots[:] = updated
                selection.configure(values=[options[0]] + [
                    f'Snapshot #{r[0]} | {r[1]} | {r[2]}' for r in snapshots])
                selection.current(1)
            else:
                result = export_report_snapshot(snapshots[selection.current() - 1][0], destination)
        except Exception as error:
            feedback.configure(text='Export failed. Any created snapshot remains saved for retry.')
            show_error('Report failed', str(error), parent=window)
            return
        report = result['paths']['html'].resolve()
        open_button.configure(state='normal', command=lambda: webbrowser.open(report.as_uri()))
        feedback.configure(text=f'Saved {report.name}. Open the report to view all results and optional downloads.')

    ttk.Button(buttons, text='Export report', style='Accent.TButton', command=export).pack(side='right')
    ttk.Button(buttons, text='Close', command=window.destroy).pack(side='right', padx=8)


def show_database_snapshot(parent):
    try:
        snapshot = database_snapshot()
    except Exception as error:
        show_error("Database snapshot failed", str(error), parent=parent)
        return
    window = tk.Toplevel(parent)
    window.title("Database Snapshot")
    window.geometry("1000x600")
    text = ScrolledText(window, wrap="word", font=("Consolas", 10))
    text.pack(fill="both", expand=True, padx=12, pady=12)
    text.insert("1.0", snapshot)
    text.configure(state="disabled")


def choose_original(parent, status_text, action):
    runs = fetch_quiz_runs()
    if not runs:
        messagebox.showinfo("Original File", "Import a CSV first.", parent=parent)
        return
    window = tk.Toplevel(parent)
    window.title("Choose Original File")
    window.geometry("700x200")
    ttk.Label(window, text="Select an imported quiz:").pack(anchor="w", padx=12, pady=12)
    choices = [f"#{r[0]} | {r[1]} | {r[2]} | {r[3] or 'Original not archived (older import)'}" for r in runs]
    selection = ttk.Combobox(window, values=choices, state="readonly", width=95)
    selection.pack(fill="x", padx=12)
    selection.current(0)
    
    def export():
        run_id = runs[selection.current()][0]
        row = fetch_original_file(run_id)
        if row is None:
            messagebox.showinfo("Original unavailable", "This quiz was imported before file archiving was added. Reimport its CSV to archive the original.", parent=window)
            return
        filename, content = row
        try:
            if action == "save":
                destination = filedialog.asksaveasfilename(parent=window, title="Save Original CSV", initialfile=filename, defaultextension=".csv", filetypes=(("CSV files", "*.csv"),))
                if not destination:
                    return
                Path(destination).write_bytes(content)
                status_text.set("Original CSV saved.")
            else:
                destination = Path(tempfile.mkdtemp(prefix="antimatch-original-")) / Path(filename).name
                destination.write_bytes(content)
                os.startfile(str(destination))
                status_text.set("Opened a copy of the original CSV in its default app.")
        except Exception as error:
            show_error("Original File", str(error), parent=window)
            return
        window.destroy()
    
    ttk.Button(window, text="Open Original" if action == "open" else "Save a Copy", command=export).pack(anchor="w", padx=12, pady=12)


def choose_quiz_for_grading(parent, on_graded):
    runs = fetch_quiz_runs()
    if not runs:
        messagebox.showinfo("Grade Quiz", "Import a quiz first.")
        return
    window = tk.Toplevel(parent)
    window.title("Grade Quiz")
    selection = ttk.Combobox(window, state="readonly", width=70,
                             values=[f"#{r[0]} | {r[1]}" for r in runs])
    selection.pack(padx=12, pady=12)
    selection.current(0)
    
    def grade():
        try:
            grade_quiz(runs[selection.current()][0])
        except Exception as error:
            show_error("Grading failed", str(error), parent=window)
            return
        window.destroy()
        on_graded()
    
    ttk.Button(window, text="Calculate Scores", command=grade).pack(pady=12)
