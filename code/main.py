"""Launch the desktop app or print a database snapshot with --print-db."""

import argparse
import sys

from database import create_tables
from maintenance import renormalize_existing_responses
from quiz_queries import print_database_snapshot


def main():
    parser = argparse.ArgumentParser(description="Anti-Match CSV importer and data viewer")
    parser.add_argument(
        "--print-db",
        action="store_true",
        help="print the current database contents and exit",
    )
    args = parser.parse_args()

    create_tables()
    renormalize_existing_responses()
    if args.print_db or not getattr(sys, "frozen", False):
        print_database_snapshot()

    if args.print_db:
        return

    import tkinter as tk
    from app import AntiMatchApp

    try:
        root = tk.Tk()
    except tk.TclError as error:
        print("Could not start the Tkinter window.")
        print(error)
        print()
        print("The database snapshot above still printed successfully.")
        print("This usually means this Python install has a broken Tcl/Tk setup.")
        print("You can still run this terminal-only check:")
        print(f"{sys.executable} code\\main.py --print-db")
        return

    AntiMatchApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
