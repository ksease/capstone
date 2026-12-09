"""Review possible duplicate submissions and inspect application errors."""
import tkinter as tk
from tkinter import messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from issues import (duplicate_submissions, fetch_errors, resolve_error,
                    submission_details, remove_duplicate_submission, show_error)


def show_issues(parent, on_changed):
    window = tk.Toplevel(parent)
    window.title('Errors and duplicate submissions')
    window.geometry('1040x650')
    window.minsize(850, 540)
    tabs = ttk.Notebook(window)
    tabs.pack(fill='both', expand=True, padx=12, pady=12)
    duplicate_page, error_page = ttk.Frame(tabs, padding=12), ttk.Frame(tabs, padding=12)
    tabs.add(duplicate_page, text='Duplicate submissions')
    tabs.add(error_page, text='Errors')
    ttk.Label(duplicate_page, wraplength=950, text=(
        'Possible duplicates within the same quiz: matching email or matching name, checked independently. '
        'Review timestamps and answers before removing a submission. No submission is removed automatically.')).pack(fill='x', pady=(0, 10))
    frame = ttk.Frame(duplicate_page)
    frame.pack(fill='both', expand=True)
    columns = ('Quiz', 'Submission ID', 'Participant', 'Email', 'Date / time', 'Matched by')
    table = ttk.Treeview(frame, columns=columns, show='headings', selectmode='browse', height=9)
    for column, width in zip(columns, (180, 95, 140, 210, 170, 90)):
        table.heading(column, text=column, anchor='w')
        table.column(column, width=width, minwidth=60)
    scroll = ttk.Scrollbar(frame, command=table.yview)
    table.configure(yscrollcommand=scroll.set)
    scroll.pack(side='right', fill='y')
    table.pack(fill='both', expand=True)
    detail = ScrolledText(duplicate_page, height=6, wrap='word', font='TkDefaultFont')
    detail.pack(fill='both', expand=True, pady=10)
    detail.configure(state='disabled')
    feedback = ttk.Label(duplicate_page, style='Muted.TLabel', wraplength=950)
    feedback.pack(fill='x')
    controls = ttk.Frame(duplicate_page)
    controls.pack(fill='x', pady=(10, 0))
    rows = {}

    def selection(event=None):
        selected = table.selection()
        remove.configure(state='normal' if selected else 'disabled')
        text = 'Select a submission to compare its answers before removing it.'
        if selected:
            row = rows[int(selected[0])]
            answers = submission_details(row['id'])
            text = (f'Submission #{row["id"]} | {row["name"]} | {row["timestamp"]}\n'
                    f'Matches: {row["identity"]}\n'
                    + ('Same name but different emails: confirm whether these are different people.\n'
                       if row['different_emails'] else '') + '\n' + '\n\n'.join(
                        f'Q{order}. {question}\n{answer or "(blank)"}' for order, question, answer in answers))
        detail.configure(state='normal')
        detail.delete('1.0', 'end')
        detail.insert('1.0', text)
        detail.configure(state='disabled')

    def refresh():
        rows.clear()
        table.delete(*table.get_children())
        for row in duplicate_submissions():
            rows[row['id']] = row
            table.insert('', 'end', iid=str(row['id']), values=(
                f'#{row["run_id"]} {row["quiz"]}', row['id'], row['name'], row['email'] or '',
                row['timestamp'], row['basis'] + (' (emails differ)' if row['different_emails'] else '')))
        feedback.configure(text=f'{len(rows)} submissions belong to possible duplicate groups.' if rows else 'No duplicate submissions found.')
        selection()

    def remove_selected():
        if not table.selection():
            return
        row = rows[int(table.selection()[0])]
        if not messagebox.askyesno('Remove duplicate submission?',
                f'Remove submission #{row["id"]} for {row["name"]} ({row["timestamp"]}) '
                f'from quiz #{row["run_id"]}?\n\n'
                + ('The names match but the emails differ; these may be different people.\n\n'
                   if row['different_emails'] else '')
                + 'All of this submission\'s answers will be removed. '
                'The remaining submissions must be graded again. Archived source files and saved reports are kept.',
                parent=window, default='no'):
            return
        try:
            remove_duplicate_submission(row['id'])
        except Exception as error:
            show_error('Removal failed', str(error), parent=window)
            refresh()
            return
        on_changed()
        refresh()
        refresh_errors()

    remove = ttk.Button(controls, text='Remove selected submission', command=remove_selected, state='disabled')
    remove.pack(side='left')
    ttk.Button(controls, text='Refresh', command=refresh).pack(side='left', padx=8)
    table.bind('<<TreeviewSelect>>', selection)

    show_resolved = tk.BooleanVar(value=False)
    error_rows = {}
    error_frame = ttk.Frame(error_page)
    error_frame.pack(fill='both', expand=True)
    error_table = ttk.Treeview(error_frame, columns=('When', 'Type', 'Message'), show='headings', height=8,
                               selectmode='browse')
    for column, width in (('When', 160), ('Type', 160), ('Message', 600)):
        error_table.heading(column, text=column, anchor='w')
        error_table.column(column, width=width)
    error_table.pack(side='left', fill='both', expand=True)
    error_scroll = ttk.Scrollbar(error_frame, command=error_table.yview)
    error_scroll.pack(side='right', fill='y')
    error_table.configure(yscrollcommand=error_scroll.set)
    error_detail = ScrolledText(error_page, height=8, wrap='word', font='TkDefaultFont')
    error_detail.pack(fill='both', expand=True, pady=10)
    error_detail.configure(state='disabled')
    error_feedback = ttk.Label(error_page, style='Muted.TLabel')
    error_feedback.pack(fill='x')
    error_controls = ttk.Frame(error_page)
    error_controls.pack(fill='x', pady=(10, 0))

    def error_selection(event=None):
        chosen = error_table.selection()
        text = 'Select an error to read its details.'
        if chosen:
            row = error_rows[int(chosen[0])]
            text = f'{row[1]} (UTC) | {row[2]}\n{row[3]}\n\n{row[4]}'
        error_detail.configure(state='normal')
        error_detail.delete('1.0', 'end')
        error_detail.insert('1.0', text)
        error_detail.configure(state='disabled')
        resolved_button.configure(state='normal' if chosen and not error_rows[int(chosen[0])][5] else 'disabled')

    def refresh_errors():
        error_rows.clear()
        error_table.delete(*error_table.get_children())
        for row in fetch_errors(show_resolved.get()):
            error_rows[row[0]] = row
            error_table.insert('', 'end', iid=str(row[0]), values=(row[1], row[2] + (' (resolved)' if row[5] else ''), row[3]))
        error_feedback.configure(text=f'{len(error_rows)} logged events.' if error_rows else 'No unresolved errors.')
        error_selection()

    def mark_resolved():
        if error_table.selection():
            resolve_error(int(error_table.selection()[0]))
            refresh_errors()
            on_changed()

    resolved_button = ttk.Button(error_controls, text='Mark resolved', command=mark_resolved, state='disabled')
    resolved_button.pack(side='left')
    ttk.Button(error_controls, text='Refresh', command=refresh_errors).pack(side='left', padx=8)
    ttk.Checkbutton(error_controls, text='Show resolved / removal history', variable=show_resolved,
                    command=refresh_errors).pack(side='left', padx=8)
    error_table.bind('<<TreeviewSelect>>', error_selection)
    refresh()
    refresh_errors()
