"""Main desktop window: controls, response tables, and user actions."""

import tkinter as tk
from tkinter import filedialog, font, messagebox, ttk

from csv_import import import_csv, inspect_csv
from import_dialog import choose_import_columns
from database import clear_data
from dialogs import choose_original, choose_quiz_for_grading, show_database_snapshot
from dialogs import choose_quiz_action, show_question_review, export_quiz_report
from grading import fetch_score_rows
from theme import apply_theme, table_preview
from issues import duplicate_submissions, fetch_errors, record_error, show_error
from issues_dialog import show_issues
from quiz_queries import (
    fetch_question_rows,
    fetch_response_rows,
    print_database_snapshot,
    review_answer_at_index,
)


RESPONSE_COLUMNS = ("Participant", "Question", "Original Answer", "Normalized Answer", "Date / time")

QUESTION_COLUMNS = (
    "Quiz",
    "Order",
    "Question",
    "Normalized Answer",
    "Count",
    "Players",
    "Review",
)

RESPONSE_WIDTHS = {"Participant": 90, "Question": 350,
                   "Original Answer": 195, "Normalized Answer": 195, "Date / time": 170}

QUESTION_WIDTHS = {
    "Quiz": 140,
    "Order": 50,
    "Question": 330,
    "Normalized Answer": 180,
    "Count": 50,
    "Players": 180,
    "Review": 90,
}


class AntiMatchApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Anti-Match | Quiz workspace")
        self.root.geometry("1280x720")
        self.root.minsize(1000, 640)
        apply_theme(root)
        self.root.report_callback_exception = self._callback_error
        self.root.bind("<<IssuesChanged>>", self._refresh_issue_count)

        self.status_text = tk.StringVar(value="Choose a CSV to import, or show existing data.")
        self.current_view = "responses"

        menu = tk.Menu(self.root)
        originals = tk.Menu(menu, tearoff=False)
        originals.add_command(label="Open Original...", command=lambda: choose_original(self.root, self.status_text, "open"))
        originals.add_command(label="Save a Copy...", command=lambda: choose_original(self.root, self.status_text, "save"))
        menu.add_cascade(label="Original File", menu=originals)
        self.root.configure(menu=menu)
        self._build_controls()
        self._build_table()
        self.show_response_view()

    def _build_controls(self):
        sidebar = ttk.Frame(self.root, width=172, padding=(8, 14))
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        ttk.Label(sidebar, text="Anti-Match", font="TkHeadingFont").pack(
            anchor="w", padx=10, pady=(0, 18))
        self.nav_buttons = {}
        for key, label, command in (("responses", "Responses", self.show_response_view),
                                    ("questions", "Answer counts", self.show_question_view),
                                    ("scores", "Scores & standings", self.show_scores)):
            button = ttk.Button(sidebar, text=label, command=command, style="Nav.TButton")
            button.pack(fill="x", pady=2)
            self.nav_buttons[key] = button
        ttk.Separator(sidebar).pack(fill="x", pady=14)
        for label, command in (
            ("Review questions", lambda: choose_quiz_action(self.root, "Review Questions",
                lambda run: show_question_review(self.root, run, self.show_question_view))),
            ("Grade a quiz", lambda: choose_quiz_for_grading(self.root, self.show_scores)),
            ("Export report", lambda: choose_quiz_action(self.root, "Generate Report",
                lambda run: export_quiz_report(self.root, run, self.show_scores))),
            ("Database snapshot", lambda: show_database_snapshot(self.root))):
            ttk.Button(sidebar, text=label, command=command, style="Nav.TButton").pack(fill="x", pady=2)
        self.errors_button = ttk.Button(sidebar, text="Errors", style="Nav.TButton",
                                        command=lambda: show_issues(self.root, self.refresh_view))
        self.errors_button.pack(fill="x", pady=(12, 2))
        ttk.Button(sidebar, text="Clear all data", command=self.clear_data,
                   style="Nav.TButton").pack(side="bottom", fill="x")
        ttk.Separator(self.root, orient="vertical").pack(side="left", fill="y")
        self.workspace = ttk.Frame(self.root, padding=(14, 12))
        self.workspace.pack(side="left", fill="both", expand=True)
        header = ttk.Frame(self.workspace)
        header.pack(fill="x", pady=(0, 10))
        self.page_title = ttk.Label(header, style="Title.TLabel")
        self.page_title.pack(side="left")
        self.count_label = ttk.Label(header, style="Muted.TLabel")
        self.count_label.pack(side="left", padx=14)
        ttk.Button(header, text="Import CSV", style="Accent.TButton",
                   command=self.import_data).pack(side="right")
        self.review_controls = ttk.Frame(self.workspace)
        for label, value in (("Mark correct", 1), ("Mark incorrect", 0), ("Mark pending", None)):
            ttk.Button(self.review_controls, text=label,
                       command=lambda v=value: self.review_answer(v)).pack(side="left", padx=(0, 8))
        self.feedback = ttk.Label(self.workspace, textvariable=self.status_text, style="Muted.TLabel")
        self.feedback.pack(side="bottom", fill="x", pady=(6, 0))
        self.workspace.bind("<Configure>", lambda event: self.feedback.configure(
            wraplength=max(200, event.width - 28)))

    def _refresh_issue_count(self, event=None):
        issue_count = len(duplicate_submissions()) + len(fetch_errors())
        self.errors_button.configure(text=f"Errors ({issue_count})" if issue_count else "Errors")

    def _callback_error(self, kind, error, trace):
        import traceback
        record_error('Application error', str(error), ''.join(traceback.format_exception(kind, error, trace)))
        self._refresh_issue_count()
        messagebox.showerror('Application error', str(error), parent=self.root)

    def refresh_view(self):
        {"responses": self.show_response_view, "questions": self.show_question_view,
         "scores": self.show_scores}[self.current_view]()

    def _update_page(self, count):
        title, unit = {"responses": ("Responses", "responses"),
                       "questions": ("Answer counts", "answer groups"),
                       "scores": ("Scores & standings", "graded submissions")}[self.current_view]
        self._refresh_issue_count()
        self.page_title.configure(text=title)
        self.count_label.configure(text=f"{count:,} {unit}")
        for key, button in self.nav_buttons.items():
            button.configure(style="Selected.Nav.TButton" if key == self.current_view else "Nav.TButton")
        self.review_controls.pack_forget()
        if self.current_view == "questions":
            self.review_controls.pack(fill="x", pady=(0, 8), before=self.panes)
        if self.current_view in ("responses", "questions"):
            self.horizontal_scroll.grid_remove()
            self.question_scroll_controls.grid()
            self._render_questions()
        else:
            self.horizontal_scroll.grid()
            self.question_scroll_controls.grid_remove()
        self._show_inspector()

    def _build_table(self):
        self.panes = ttk.Panedwindow(self.workspace, orient="vertical")
        self.panes.pack(fill="both", expand=True)
        frame = ttk.Frame(self.panes)
        self.table_frame = frame
        self.panes.add(frame, weight=3)

        self.table = ttk.Treeview(frame, show="headings", selectmode="browse")
        self.table.tag_configure("even", background="#ffffff")
        self.table.tag_configure("odd", background="#f3f6fa")
        vertical_scroll = ttk.Scrollbar(frame, orient="vertical", command=self.table.yview)
        horizontal_scroll = ttk.Scrollbar(frame, orient="horizontal", command=self.table.xview)
        self.horizontal_scroll = horizontal_scroll
        self.table.configure(
            yscrollcommand=vertical_scroll.set,
            xscrollcommand=horizontal_scroll.set,
        )

        self.table.grid(row=0, column=0, sticky="nsew")
        vertical_scroll.grid(row=0, column=1, sticky="ns")
        horizontal_scroll.grid(row=1, column=0, sticky="ew")

        self.question_offset = 0
        self.question_scroll_controls = ttk.Frame(frame)
        self.question_scroll_controls.grid(row=2, column=0, sticky="ew", pady=(3, 0))
        ttk.Label(self.question_scroll_controls, text="Question text", style="Muted.TLabel").pack(side="left", padx=(0, 8))
        self.question_scroll = ttk.Scrollbar(self.question_scroll_controls, orient="horizontal",
                                             command=self._scroll_questions)
        self.question_scroll.pack(side="left", fill="x", expand=True)
        self.table.bind("<Configure>", lambda event: self._render_questions())
        self.table.bind("<ButtonRelease-1>", lambda event: self._render_questions(), add="+")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        self.rows = {}
        self.inspector = ttk.Frame(self.panes, padding=(0, 8, 0, 0))
        ttk.Label(self.inspector, text="Selected response - full text and metadata",
                  style="Muted.TLabel").pack(anchor="w", pady=(0, 4))
        body = ttk.Frame(self.inspector)
        body.pack(fill="both", expand=True)
        self.detail_text = tk.Text(body, wrap="word", height=7, relief="solid", borderwidth=1,
                                   padx=10, pady=6, background="white", foreground="#24282c",
                                   font="TkDefaultFont", selectbackground="#d7e6e8")
        detail_scroll = ttk.Scrollbar(body, command=self.detail_text.yview)
        self.detail_text.configure(yscrollcommand=detail_scroll.set)
        detail_scroll.pack(side="right", fill="y")
        self.detail_text.pack(fill="both", expand=True)
        self.detail_text.configure(state="disabled")
        self.table.bind("<<TreeviewSelect>>", self._show_inspector)

    def _question_extent(self):
        text_font = font.nametofont("TkDefaultFont")
        question_index = 5 if self.current_view == "responses" else 2
        texts = {table_preview(row[question_index]) for row in self.rows.values()}
        width = max((text_font.measure(text) for text in texts), default=0)
        viewport = max(1, self.table.column("Question", "width") - 12)
        return text_font, width, viewport

    def _scroll_questions(self, action, value, units=None):
        if self.current_view not in ("responses", "questions"):
            return
        _, width, viewport = self._question_extent()
        if action == "moveto":
            self.question_offset = round(float(value) * width)
        else:
            self.question_offset += int(value) * (viewport if units == "pages" else 24)
        self._render_questions()

    def _render_questions(self):
        """Move only question text; retain full source values for the inspector."""
        if self.current_view not in ("responses", "questions") or not self.rows:
            return
        text_font, width, viewport = self._question_extent()
        self.question_offset = max(0, min(self.question_offset, max(0, width - viewport)))
        rendered = {}
        question_index = 5 if self.current_view == "responses" else 2
        for item, row in self.rows.items():
            text = table_preview(row[question_index])
            if text not in rendered:
                # Binary search locates the character at the requested pixel offset.
                low, high = 0, len(text)
                offset = min(self.question_offset, max(0, text_font.measure(text) - viewport))
                while low < high:
                    middle = (low + high + 1) // 2
                    if text_font.measure(text[:middle]) <= offset:
                        low = middle
                    else:
                        high = middle - 1
                rendered[text] = text[low:]
            self.table.set(item, "Question", rendered[text])
        self.question_scroll.set(self.question_offset / max(width, 1),
                                 min(1, (self.question_offset + viewport) / max(width, 1)))

    def _show_inspector(self, event=None):
        if self.current_view == "responses":
            if str(self.inspector) not in self.panes.panes():
                self.panes.add(self.inspector, weight=1)
        else:
            if str(self.inspector) in self.panes.panes():
                self.panes.forget(self.inspector)
            return
        selected = self.table.selection()
        row = self.rows.get(selected[0]) if selected else None
        if row:
            quiz, timestamp, participant, email, order, question, original, normalized = row
            text = (f"Participant: {participant}\nQuestion {order}: {question}\n\n"
                    f"Original Answer:\n{original}\n\nNormalized Answer:\n{normalized}\n\n"
                    f"Quiz: {quiz}\nTimestamp: {timestamp}\nEmail: {email or '(not provided)'}")
        else:
            text = "Select a response to read the full question, both answers, and submission details."
        self.detail_text.configure(state="normal")
        self.detail_text.delete("1.0", "end")
        self.detail_text.insert("1.0", text)
        self.detail_text.configure(state="disabled")


    def import_data(self):
        file_path = filedialog.askopenfilename(
            title="Choose CSV file",
            filetypes=(("CSV files", "*.csv"), ("All files", "*.*")),
        )
        if not file_path:
            return

        self.status_text.set("Importing CSV...")
        self.root.update_idletasks()
        try:
            fields, suggested = inspect_csv(file_path)
            mapping = choose_import_columns(self.root, fields, suggested)
            if mapping is None:
                self.status_text.set("Import cancelled.")
                return
            stats = import_csv(file_path, column_mapping=mapping)
        except Exception as error:
            self.status_text.set("Import failed. No quiz was imported.")
            show_error("Import failed", str(error), details=file_path)
            return

        self.show_response_view()
        print_database_snapshot()
        self.status_text.set(
            "Imported {participants} participants, {questions} questions, "
            "{responses} responses.".format(**stats)
            + (" Possible duplicate submissions found; open Errors to review."
               if any(row["run_id"] == stats["quiz_run_id"] for row in duplicate_submissions()) else "")
        )

    def clear_data(self):
        if not messagebox.askyesno("Clear all quiz data?",
                "This permanently removes every imported quiz, review, score, and archived original. "
                "Your CSV files on disk are kept.", parent=self.root, default="no"):
            return
        try:
            clear_data()
        except Exception as error:
            show_error("Clear failed", str(error))
            return

        if self.current_view == "questions":
            self.show_question_view()
        elif self.current_view == "scores":
            self.show_scores()
        else:
            self.show_response_view()
        self.status_text.set("Data cleared")

    def show_response_view(self):
        self.current_view = "responses"
        self._set_table_columns(RESPONSE_COLUMNS, RESPONSE_WIDTHS)
        rows = fetch_response_rows()
        self._replace_rows(rows)

        self.status_text.set("" if rows else "Import a CSV to get started.")

    def show_question_view(self):
        self.current_view = "questions"
        self._set_table_columns(QUESTION_COLUMNS, QUESTION_WIDTHS)
        rows = fetch_question_rows()
        self._replace_rows(rows)

        self.status_text.set("Select an answer group to mark it correct, incorrect, or pending." if rows
                             else "Import a CSV to get started.")

    def _set_table_columns(self, columns, widths):
        self.table.configure(columns=columns)
        for column in columns:
            self.table.heading(column, text=column, anchor="w")
            self.table.column(column, width=widths[column], minwidth=80, anchor="w", stretch=True)
        if self.current_view == "responses":
            self.table.column("Participant", width=font.nametofont("TkDefaultFont").measure("Participant") + 18,
                              stretch=False)
        if self.current_view == "questions":
            for column in ("Order", "Count"):
                self.table.column(column, width=font.nametofont("TkDefaultFont").measure(column) + 18,
                                  minwidth=40, stretch=False)
        self.table.xview_moveto(0)

    def review_answer(self, correct):
        if self.current_view != "questions" or not self.table.selection():
            messagebox.showinfo("Review", "Select an answer in Answer Counts first.")
            return
        index = self.table.index(self.table.selection()[0])
        review_answer_at_index(index, correct)
        self.show_question_view()
        self.status_text.set("Review saved. Grade the quiz again to refresh its scores.")

    def show_scores(self):
        self.current_view = "scores"
        columns = ("Quiz", "Submission ID", "Participant", "Timestamp", "Questions Graded", "Total Score")
        self._set_table_columns(columns, {column: 160 for column in columns})
        self._replace_rows(fetch_score_rows())
        self.status_text.set("Lower is better. Incorrect answers score the largest correct/pending group count + their own group count. Pending answers count as correct. Grade again after review changes.")

    def _replace_rows(self, rows):
        for row_id in self.table.get_children():
            self.table.delete(row_id)

        self.rows = {}
        self.question_offset = 0
        self.question_scroll.set(0, 1)
        for index, row in enumerate(rows):
            values = (row[2], row[5], row[6], row[7], row[1]) if self.current_view == "responses" else row
            item = self.table.insert("", "end", values=tuple(table_preview(value) for value in values), tags=("even" if index % 2 == 0 else "odd",))
            self.rows[item] = row
        self._update_page(len(rows))

