# Anti-Match

A Python desktop app for importing quiz submissions, grouping normalized answers,
reviewing correctness and equivalent answers, and calculating Anti-Match scores.
Lower total scores win.

## Download the Windows executable

Open [GitHub Releases](https://github.com/ksease/capstone/releases/latest) and
expand **Assets**. Download `AntiMatch.exe` and double-click it to run.
Python is not required. The **Source code** ZIP is a separate download and does
not contain the executable. If Windows blocks the executable, leave protection
enabled and use the source instructions below while the detection is reviewed.

Packaged runs save data at `%LOCALAPPDATA%\AntiMatch\antimatch.db`.

## Run from GitHub source

Install Python 3.10 or newer with Tkinter support. On Windows, the standard
Python installer includes Tkinter. No additional Python packages are required.

On the [repository page](https://github.com/ksease/capstone), choose
**Code → Download ZIP**. Right-click the downloaded ZIP and choose **Extract All**.
Open the extracted `capstone-main` folder containing `code/` and this README.
Open a terminal in that folder (in Windows File Explorer, type `powershell` in
the address bar and press Enter), then run:

```powershell
python code/main.py
```

If `python` is not recognized but the Python launcher is installed, try
`py -3 code/main.py`. If neither command works, install Python from
[python.org](https://www.python.org/downloads/windows/), including Tcl/Tk and
the Python command on PATH, then reopen the terminal.

The app creates `antimatch.db` in the project folder on first launch. Keep the
folder writable. The database stores imported submissions, review decisions,
scores, and copies of the original CSVs. It is excluded from Git.

## Import a CSV

Use one header row and one row per submission, with one column per quiz question.
Columns can appear in any order.

1. Click **Import CSV** and choose your file.
2. Check the suggested player/name, email, and timestamp columns. Player/name is
   required; email and timestamp are optional.
3. Select only quiz question columns in the list. Highlighted rows are selected;
   Ctrl-click toggles individual columns. Leave extra personal fields unselected.
4. Click **Import selected columns**.

Common personal fields are excluded from the suggested questions. Review unfamiliar
headers before importing. Excluded columns do not affect scoring, but remain in the
archived original CSV. Use UTF-8 CSV files; each row must match the header's column
count, and the selected player/name column must have a value for every submission.

## Included demos

- [Normalization demo](samples/normalization_demo.csv): six submissions showing how
  variations in capitalization, punctuation, accents, and spacing group together.
  The drink groups are `cafe: 3`, `tea: 2`, and `water: 1`.
- [SPARC demo](samples/demo/sparc_demo.csv): fictional names and emails, with
  16 submissions and nine questions. Includes intentional duplicate submissions,
  blank answers, equivalent formatting, and long multiline text.

## Review and score

- Use **Responses** to compare original and normalized answers.
- Use **Answer counts** and **Review Questions** to mark answer groups correct,
  incorrect, or pending. Review semantic equivalences manually before combining
  groups; formatting normalization does not decide correctness.
- Open **Errors** to inspect possible duplicate submissions. Nothing is removed
  automatically; confirm which submission should be removed.
- Use **Grade Quiz**, then **Scores & standings**, to view totals.
- Use **Export report** to save an HTML report. Reports can include personal
  information from the imported data; choose a suitable local destination.

## Repository contents

`code/` contains the application. `samples/` contains only the two demo CSVs.
The [General User Guide](docs/handoff/General_Guide.pdf) explains the application
workflow. The [Developer Guide](docs/handoff/Developer_Guide.pdf) describes the
implementation and maintenance.

## License

Released under the [MIT License](LICENSE).
