"""Compact, shared Windows desktop styling; no third-party dependencies."""
from tkinter import font, ttk


def apply_theme(root):
    background = "#f5f5f5"
    root.configure(background=background)
    root.option_add("*Font", "TkDefaultFont")
    root.option_add("*Background", background)
    root.option_add("*Foreground", "#24282c")
    base = font.nametofont("TkDefaultFont")
    family, size = base.actual("family"), base.actual("size")
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", font="TkDefaultFont", background=background, foreground="#24282c")
    style.configure("TButton", padding=(10, 5), background="#fafafa", bordercolor="#d2d5d7")
    style.map("TButton", background=[("active", "#e9edef")])
    style.configure("Accent.TButton", background="#466b72", foreground="white", bordercolor="#466b72")
    style.map("Accent.TButton", background=[("active", "#36565c")], foreground=[("active", "white")])
    style.configure("Nav.TButton", anchor="w", padding=(10, 7), relief="flat", borderwidth=0)
    style.configure("Selected.Nav.TButton", background="#dce6e8", foreground="#244b53")
    style.map("Selected.Nav.TButton", background=[("active", "#d0dfe2")])
    style.configure("Title.TLabel", font=(family, size + 3, "bold"))
    style.configure("Muted.TLabel", foreground="#60676c")
    style.configure("Treeview", rowheight=max(26, base.metrics("linespace") + 8), background="white", fieldbackground="white",
                    borderwidth=1, bordercolor="#d2d5d7", font="TkDefaultFont")
    style.configure("Treeview.Heading", padding=(7, 6), background="#ededed",
                    foreground="#353b40", font="TkDefaultFont", relief="flat")
    style.map("Treeview", background=[("selected", "#d7e6e8")], foreground=[("selected", "#183c43")])
    style.configure("TCombobox", padding=5)


def table_preview(value):
    """Keep multiline source text inside a single Treeview row."""
    if not isinstance(value, str):
        return value
    return (' ' + chr(0x2026) + ' ').join(value.splitlines()).expandtabs(4)
