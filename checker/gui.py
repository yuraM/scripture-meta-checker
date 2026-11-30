"""Desktop window: choose a Paratext project and the checks, run them, open the HTML report in the browser.

Standard library only (tkinter). The checks run in a background thread; the window shows the progress.
Projects are listed from the Paratext projects folder (read only); any other folder can be chosen too.
"""
from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from pathlib import Path
from tkinter import BooleanVar, Button, Frame, Label, Menu, StringVar, Tk, filedialog, messagebox, ttk

from checker import access, history
from checker.books import DEUTEROCANON, EXTRA_MATERIAL, NEW_TESTAMENT, OLD_TESTAMENT
from checker.cli import (
    CHECK_DESCRIPTIONS, book_sizes, latest_run, new_run_folder, project_books, run_checks, write_reports,
)
from checker.html_report import TXT_FOLDER
from checker.paratext_link import register as register_links
from checker.stages import GROUPS, STAGES, group_of
from checker.updates import Release, UpdateError, newer_release, remove_old, update
from checker.version import VERSION

TITLE = "Scripture checker"
# Usual places of the Paratext projects folder; the registry is asked first.
PARATEXT_FOLDERS = ("C:/My Paratext 9 Projects", "C:/My Paratext 8 Projects", "D:/My Paratext 9 Projects")
# Window and exe icon; build_exe.bat puts it next to this module inside the exe.
ICON = Path(__file__).with_name("icon.ico")
FROZEN = bool(getattr(sys, "frozen", False))  # running as checker.exe
STAGE_COLUMNS = 6  # stage boxes per row: all in one row keeps the window low
STAGE_WIDTH = 160  # pixels for the title of a stage box
FOLD_COLOR = "#0a64c8"  # the title of a group
UNRELEASED_COLOR = "#c00000"  # a check (or a group of only such checks) not in a release yet
MIXED_COLOR = "#c89b00"  # a group with released and unreleased checks (a dark yellow: readable on a light window)
UNRELEASED_STYLE = "Unreleased.TCheckbutton"
REPORTS_FOLDER = Path.home() / "Documents" / "Scripture checker reports"


def paratext_folder() -> Path | None:
    """The Paratext projects folder: from the registry (Paratext 8/9 write it there), else a usual place."""
    try:
        import winreg

        for key_path in (r"SOFTWARE\WOW6432Node\Paratext\8", r"SOFTWARE\Paratext\8"):
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path) as key:
                    folder = Path(winreg.QueryValueEx(key, "Settings_Directory")[0])
                    if folder.is_dir():
                        return folder
            except OSError:
                continue
    except ImportError:  # not Windows
        pass
    return next((Path(folder) for folder in PARATEXT_FOLDERS if Path(folder).is_dir()), None)


def find_projects(folder: Path | None) -> dict[str, Path]:
    """Project name -> folder, for every sub-folder with Settings.xml and books."""
    if not folder:
        return {}
    projects = {}
    for child in sorted(folder.iterdir(), key=lambda p: p.name.lower()):
        if (child / "Settings.xml").is_file() and not child.name.startswith(("_", ".")):
            projects[child.name] = child
    return projects


def default_report_dir(project: Path, paratext: Path | None) -> Path:
    """Next to the project (`<project>_report`), but never inside the Paratext folder: Paratext owns it."""
    if paratext and paratext.resolve() in project.resolve().parents:
        return REPORTS_FOLDER / f"{project.name}_report"
    return project.parent / f"{project.name}_report"


class CheckerWindow:
    REPORT_ITEMS = {"report": 0, "txt": 1, "accepted": 3}  # places in the menu Reports

    def __init__(self, root: Tk) -> None:
        self.root = root
        self.paratext = paratext_folder()
        self.projects = find_projects(self.paratext)
        self.events: queue.Queue = queue.Queue()

        root.title(f"{TITLE} {VERSION}")
        root.minsize(900, 640)
        frame = ttk.Frame(root, padding=14)
        frame.grid(sticky="nsew")
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)
        frame.columnconfigure(1, weight=1)

        ttk.Label(frame, text="Project:").grid(row=0, column=0, sticky="w")
        self.project = StringVar()
        self.project_box = ttk.Combobox(frame, textvariable=self.project, values=list(self.projects))
        self.project_box.grid(row=0, column=1, sticky="ew", padx=6)
        self.project_box.bind("<<ComboboxSelected>>", lambda _: self._project_changed())
        ttk.Button(frame, text="Browse...", command=self._browse_project).grid(row=0, column=2)
        hint = (f"Projects from {self.paratext}" if self.paratext
                else "Paratext projects folder not found: use Browse")
        ttk.Label(frame, text=hint, foreground="gray").grid(row=1, column=1, sticky="w", padx=6)

        ttk.Label(frame, text="Reports:").grid(row=2, column=0, sticky="w", pady=(8, 0))
        self.report_dir = StringVar()
        ttk.Entry(frame, textvariable=self.report_dir).grid(row=2, column=1, sticky="ew", padx=6, pady=(8, 0))
        ttk.Button(frame, text="Browse...", command=self._browse_reports).grid(row=2, column=2, pady=(8, 0))

        self.books = BookPicker(frame)
        self.books.grid(row=3, column=0, columnspan=3, sticky="nsew", pady=(8, 0))

        # The checks by stage (the order to fix the problems). Nothing is selected when the window opens;
        # the choice stays while the window is open.
        self.checks_frame = ttk.LabelFrame(frame, text="Checks, in the order to fix the problems", padding=6)
        self.checks_frame.grid(row=4, column=0, columnspan=3, sticky="nsew", pady=8)
        frame.rowconfigure(4, weight=1)
        self.selected: dict[str, BooleanVar] = {}
        self.folds: list[_Fold] = []
        # The role of the key decides which checks are shown (user: only the released ones). The kept role is used
        # at once; the answer of the site may change it a moment later (check_role).
        self.key_state = access.load_key_state()
        self.role = access.kept_role(self.key_state, access.now_utc())

        self.running = False
        # One row: Run, its hint or the progress bar, the buttons that open the reports.
        running_row = ttk.Frame(frame)
        running_row.grid(row=5, column=0, columnspan=3, sticky="ew")
        running_row.columnconfigure(2, weight=1)
        self.run_button = ttk.Button(running_row, text="Run checks", command=self._run, state="disabled")
        self.run_button.grid(row=0, column=0)
        self.run_hint = ttk.Label(running_row, text="Choose at least one check", foreground="gray")
        self.run_hint.grid(row=0, column=1, padx=(8, 0))
        self._build_checks()
        self.progress = ttk.Progressbar(running_row, mode="determinate")
        self.progress.grid(row=0, column=2, sticky="ew", padx=8)
        self._build_rest(frame, running_row)
        root.after(100, self._poll)

    def _build_checks(self) -> None:
        """The stage boxes with the checks the role may run. Built again when the role changes; the ticks of
        checks that stay are kept."""
        checks = self.checks_frame
        for child in checks.winfo_children():
            child.destroy()
        kept = {name for name, var in self.selected.items() if var.get()}
        self.selected = {}
        self.folds = []
        allowed = set(access.visible_checks(self.role, (n for _, names in STAGES for n in names)))
        # Checks that are not in a release yet are red; a group with released and unreleased checks is yellow
        # (only beta and admin see them; user decision 2026-11-30).
        ttk.Style(self.root).configure(UNRELEASED_STYLE, foreground=UNRELEASED_COLOR)
        for index, (title, all_names) in enumerate(STAGES):
            names = tuple(name for name in all_names if name in allowed)
            row, column = divmod(index, STAGE_COLUMNS)
            # "Unit 3. Characters and punctuation" on two lines: the boxes stand in one row.
            number, _, name = title.partition(". ")
            label = ttk.Label(checks, text=f"{number}\n{name}", wraplength=STAGE_WIDTH)
            box = ttk.LabelFrame(checks, labelwidget=label, padding=(4, 2))
            box.grid(row=row, column=column, sticky="nsew", padx=(0, 4))
            box.columnconfigure(0, weight=1)
            checks.columnconfigure(column, weight=1, uniform="stage")
            # In the order of STAGES. A group is a folded list at the place of its first check: a click on its
            # name shows its checks (numbered in the order to fix them), the box on the right selects them all.
            placed: set[str] = set()
            line = 0
            for name in names:
                group = group_of(name)
                if not group:
                    self._check_button(box, name, name).grid(row=line, column=0, sticky="w")
                elif group not in placed:
                    placed.add(group)
                    group_names = [check for check in next(members for _, title, members in GROUPS
                                                            if title == group) if check in allowed]
                    fold = self._fold(box, group, group_names)
                    fold.grid(row=line, column=0, sticky="ew")
                    for step, check in enumerate(group_names, start=1):
                        text = f"{step}. {check}" if len(group_names) > 1 else check
                        self._check_button(fold.body, check, text).grid(row=step, column=0, sticky="w")
                else:
                    continue
                line += 1
            box.rowconfigure(line, weight=1)
            buttons = ttk.Frame(box)
            buttons.grid(row=line + 1, column=0, sticky="sw", pady=(4, 2))
            ttk.Button(buttons, text="All", width=5,
                       command=lambda n=names: self._set(n, True)).grid(row=0, column=0)
            ttk.Button(buttons, text="None", width=5,
                       command=lambda n=names: self._set(n, False)).grid(row=0, column=1, padx=2)
        # Under the stages, above Run: the buttons for all checks.
        all_buttons = ttk.Frame(checks)
        all_buttons.grid(row=len(STAGES) // STAGE_COLUMNS + 1, column=0, columnspan=STAGE_COLUMNS, sticky="w",
                         pady=(6, 0))
        everything = list(self.selected)
        ttk.Button(all_buttons, text="Select all", command=lambda: self._set(everything, True)).grid(row=0, column=0)
        ttk.Button(all_buttons, text="Clear all",
                   command=lambda: self._set(everything, False)).grid(row=0, column=1, padx=(4, 0))
        for name in kept & set(self.selected):
            self.selected[name].set(True)
        self._refresh_folds()
        self._refresh_run()

    def _build_rest(self, frame, running_row) -> None:
        root = self.root
        # Problems accepted in the reports ("not a problem"): the list can be cleared here.
        # Open report stays next to Run; the txt folder and the accepted problems are in the menu Reports.
        self.open_button = ttk.Button(running_row, text="Open report", command=self._open, state="disabled")
        self.open_button.grid(row=0, column=3)
        # The buttons open the reports in the Reports folder, also ones of an earlier run.
        self.report_dir.trace_add("write", lambda *_: self._refresh_buttons())
        # Back from the browser (where Accept was clicked): count the accepted problems again.
        # (The event comes from the widget that gets the focus, not from the window itself; reading the small list
        # each time is cheap.)
        root.bind("<FocusIn>", lambda _event: self._refresh_buttons())
        self.status = StringVar(value="Choose a project and press Run checks.")
        ttk.Label(frame, textvariable=self.status, wraplength=900).grid(row=6, column=0, columnspan=3, sticky="w",
                                                                         pady=(6, 0))
        # The menu bar, as in other programs. Reports: the newest run in the Reports folder (also an earlier one) and
        # the problems marked Accept in the reports (hidden in the next reports; the list can be cleared here).
        menu_bar = Menu(root)
        self.reports_menu = Menu(menu_bar, tearoff=False)
        self.reports_menu.add_command(label="Open report", command=self._open, state="disabled")
        self.reports_menu.add_command(label="Open txt folder", command=self._open_folder, state="disabled")
        self.reports_menu.add_separator()
        self.reports_menu.add_command(label="Accepted problems...", command=self._show_accepted, state="disabled")
        menu_bar.add_cascade(label="Reports", menu=self.reports_menu)
        # Key: the key (its end) and the role, and another key.
        self.key_menu = Menu(menu_bar, tearoff=False)
        self.key_menu.add_command(label="", state="disabled")  # "Key …WUDX: user (released checks)"
        self.key_menu.add_separator()
        self.key_menu.add_command(label="Change key...", command=self._change_key)
        self.key_menu.add_command(label="Get a key on scripturechecker.org", command=lambda: webbrowser.open(access.SITE))
        menu_bar.add_cascade(label="Key", menu=self.key_menu)
        root.configure(menu=menu_bar)
        self._show_key()
        # Shown only when GitHub has a newer release (check_for_update).
        self.update_row = ttk.Frame(frame)
        self.update_text = StringVar()
        ttk.Label(self.update_row, textvariable=self.update_text, foreground="#0a64c8").grid(row=0, column=0)
        self.release: Release | None = None
        # The exe updates itself; started from Python, the button opens the release page.
        self.update_button = ttk.Button(self.update_row, text="Update" if FROZEN else "Download",
                                        command=self._update)
        self.update_button.grid(row=0, column=1, padx=(8, 0))

    def _show_key(self) -> None:
        key = self.key_state.get("key", "")
        shown = f"…{key[-4:]}" if len(key) > 4 else key
        more = "all checks" if self.role in access.FULL_ROLES else "released checks"
        self.key_menu.entryconfigure(0, label=f"Key {shown}: {self.role} ({more})")

    def check_role(self) -> None:
        """Ask the site for the role of the key in the background, then send the records kept without internet."""
        def ask() -> None:
            role = _quietly(access.refresh_role, VERSION)
            if role is not None:
                self.events.put(("role", role))
            _quietly(access.send_queue)
        threading.Thread(target=ask, daemon=True).start()

    def _set_role(self, role: str) -> None:
        self.key_state = access.load_key_state()
        changed = role != self.role
        self.role = role
        self._show_key()
        if changed:
            self._build_checks()

    def _change_key(self) -> None:
        if self.running:
            messagebox.showinfo(TITLE, "Wait until the checks end, then change the key.")
            return
        key = ask_key(self.root, self.key_state.get("key", ""))
        if not key or access.same_key(key, self.key_state.get("key", "")):
            return
        self.key_state = access.save_key(key)
        self._set_role(access.kept_role(self.key_state, access.now_utc()))  # user until the site answers
        self.check_role()

    def _send_record(self, results, seconds: float, project: dict | None, sizes: dict) -> None:
        """Keep the record of the run and send the queue in the background (kept when there is no internet)."""
        key = self.key_state.get("key", "")
        if not key:
            return
        try:
            access.add_record(key, access.run_record(results, VERSION, seconds, project=project, sizes=sizes))
        except OSError:  # no rights to write the queue: the run itself is fine
            return
        threading.Thread(target=_quietly, args=(access.send_queue,), daemon=True).start()

    def check_for_update(self) -> None:
        """Ask GitHub in the background whether a newer release exists; the answer comes through the queue."""
        def ask() -> None:
            found = newer_release(VERSION)
            if found:
                self.events.put(("update", found))
        threading.Thread(target=ask, daemon=True).start()

    def _update(self) -> None:
        """Update button: download the new exe in the background, swap the files, start the new version."""
        release = self.release
        if release is None:
            return
        if not FROZEN or not release.url:
            webbrowser.open(release.page)
            return
        if self.running:
            messagebox.showinfo(TITLE, "Wait until the checks end, then press Update again.")
            return
        self.running = True  # no Run while the file is downloaded
        self._refresh_run()
        self.update_button.configure(state="disabled")
        self.status.set(f"Downloading version {release.tag.lstrip('vV')}...")
        exe = Path(sys.executable)

        def work() -> None:
            try:
                update(release, exe, lambda done, total: self.events.put(("update-progress", done, total)))
                self.events.put(("update-done", exe))
            except UpdateError as error:
                self.events.put(("update-error", str(error)))
        threading.Thread(target=work, daemon=True).start()

    def _check_button(self, parent, name: str, text: str) -> ttk.Checkbutton:
        var = self.selected[name] = BooleanVar(value=False)
        var.trace_add("write", lambda *_: (self._refresh_run(), self._refresh_folds()))
        released = name in access.RELEASED_CHECKS
        button = ttk.Checkbutton(parent, text=text, variable=var, style="TCheckbutton" if released else UNRELEASED_STYLE)
        _Tooltip(button, CHECK_DESCRIPTIONS.get(name, "") + ("" if released else " (Not released yet.)"))
        return button

    def _fold(self, parent, title: str, names) -> _Fold:
        unreleased = sum(name not in access.RELEASED_CHECKS for name in names)
        color = UNRELEASED_COLOR if unreleased == len(names) else MIXED_COLOR if unreleased else FOLD_COLOR
        fold = _Fold(parent, title, tuple(names), self._set, color)
        self.folds.append(fold)
        return fold

    def _refresh_folds(self) -> None:
        for fold in self.folds:
            fold.show(sum(self.selected[name].get() for name in fold.names if name in self.selected))

    def _set(self, names, value: bool) -> None:
        for name in names:
            self.selected[name].set(value)

    def _refresh_run(self) -> None:
        """Run works only when a check is selected and no run is going on."""
        chosen = any(var.get() for var in self.selected.values())
        self.run_button.configure(state="normal" if chosen and not self.running else "disabled")
        self.run_hint.configure(text="" if chosen else "Choose at least one check")

    def _project_path(self) -> Path | None:
        text = self.project.get().strip()
        if not text:
            return None
        return self.projects.get(text, Path(text))

    def _project_changed(self) -> None:
        project = self._project_path()
        if project:
            self.report_dir.set(str(default_report_dir(project, self.paratext)))
        books = []
        if project and (project / "Settings.xml").is_file():
            try:
                books = project_books(project)
            except Exception:  # unreadable Settings.xml: Run shows the error
                books = []
        self.books.set_books(books)

    def _browse_project(self) -> None:
        folder = filedialog.askdirectory(title="Choose a Paratext project folder",
                                         initialdir=str(self.paratext or Path.home()))
        if folder:
            self.project.set(folder)
            self._project_changed()

    def _browse_reports(self) -> None:
        folder = filedialog.askdirectory(title="Choose a folder for the reports")
        if folder:
            self.report_dir.set(folder)

    def _run(self) -> None:
        project = self._project_path()
        if not project or not (project / "Settings.xml").is_file():
            messagebox.showerror(TITLE, "Choose a Paratext project folder (a folder with Settings.xml).")
            return
        checks = [name for name, var in self.selected.items() if var.get()]
        if not checks:
            messagebox.showerror(TITLE, "Choose at least one check.")
            return
        if self.books.codes() and not self.books.selected:
            messagebox.showerror(TITLE, "Choose at least one book.")
            return
        # None = every file of the folder, also one that is not in the list.
        books = None if self.books.all_selected() else self.books.selected_codes()
        report_dir = Path(self.report_dir.get().strip() or default_report_dir(project, self.paratext))
        self.report_dir.set(str(report_dir))
        self.running = True
        self._refresh_run()
        self._refresh_buttons()
        self.progress.configure(value=0, maximum=1)
        threading.Thread(target=self._work, args=(project, checks, books, report_dir), daemon=True).start()

    def _work(self, project: Path, checks: list[str], books: list[str] | None, report_dir: Path) -> None:
        """Runs in the background thread; talks to the window only through the queue."""
        started = time.monotonic()
        try:
            skipped: dict[str, str] = {}
            notes: dict[str, str] = {}
            progress = lambda done, total, what: self.events.put(("progress", done, total, what))  # noqa: E731
            findings = list(run_checks(project, checks, books, None, skipped, progress, notes))
            self.events.put(("progress", 1, 1, "writing the reports"))
            run = new_run_folder(report_dir)
            results = write_reports(project, findings, checks, run, True, skipped, notes, books)
            seconds = time.monotonic() - started
            try:  # for the statistics of the site only: a problem here never stops the run
                info, sizes = access.project_info(project), book_sizes(project, books)
            except Exception:
                info, sizes = None, {}
            self.events.put(("done", results, run / "index.html", seconds, info, sizes))
        except Exception:  # shown to the user, the window stays open
            self.events.put(("error", traceback.format_exc()))

    def _poll(self) -> None:
        try:
            while True:
                event = self.events.get_nowait()
                if event[0] == "progress":
                    _, done, total, what = event
                    self.progress.configure(value=done, maximum=total)
                    self.status.set(f"Checking: {what}")
                elif event[0] == "done":
                    _, results, index, seconds, project, sizes = event
                    self._send_record(results, seconds, project, sizes)
                    errors = sum(r.errors for r in results)
                    warnings = sum(r.warnings for r in results)
                    compared = [r for r in results if r.new is not None]
                    since = (f" Since the last run: {sum(r.new for r in compared)} new, "
                             f"{sum(r.fixed for r in compared)} fixed." if compared else "")
                    self.status.set(f"Done: {errors} errors, {warnings} warnings.{since} Report: {index}")
                    self.running = False
                    self._refresh_run()
                    self._refresh_buttons()
                    self._open()
                elif event[0] == "role":
                    self._set_role(event[1])
                elif event[0] == "update":
                    self.release = event[1]
                    self.update_text.set(
                        f"A new version is ready: {self.release.tag.lstrip('vV')} (this is {VERSION}).")
                    self.update_row.grid(row=7, column=0, columnspan=3, sticky="w", pady=(6, 0))
                elif event[0] == "update-progress":
                    _, done, total = event
                    self.progress.configure(value=done, maximum=total or max(done, 1))
                    if total:
                        self.status.set(f"Downloading: {done * 100 // total}%")
                elif event[0] == "update-done":
                    # The new exe starts with a fresh environment (PYINSTALLER_RESET_ENVIRONMENT, set in main).
                    subprocess.Popen([str(event[1])], close_fds=True)
                    self.root.destroy()
                    return
                elif event[0] == "update-error":
                    self.running = False
                    self._refresh_run()
                    self.update_button.configure(state="normal")
                    self.progress.configure(value=0)
                    self.status.set("The update failed. The program was not changed.")
                    messagebox.showerror(TITLE, f"{event[1]}\n\nThe program was not changed. "
                                                "The release page opens: download the new version there.")
                    if self.release:
                        webbrowser.open(self.release.page)
                elif event[0] == "error":
                    self.status.set("The checks stopped with an error.")
                    self.running = False
                    self._refresh_run()
                    messagebox.showerror(TITLE, f"The checks stopped with an error:\n\n{event[1][-2000:]}")
        except queue.Empty:
            pass
        self.root.after(100, self._poll)

    def _report_paths(self) -> tuple[Path, Path] | None:
        """(index.html, txt folder) of the newest run in the Reports folder."""
        text = self.report_dir.get().strip()
        run = latest_run(Path(text)) if text else None
        return (run / "index.html", run / TXT_FOLDER) if run else None

    def _refresh_buttons(self) -> None:
        paths = self._report_paths()
        running = self.running
        self.open_button.configure(state="normal" if paths and paths[0].is_file() and not running else "disabled")
        self.reports_menu.entryconfigure(self.REPORT_ITEMS["report"],
                                         state="normal" if paths and paths[0].is_file() and not running else "disabled")
        self.reports_menu.entryconfigure(self.REPORT_ITEMS["txt"],
                                         state="normal" if paths and paths[1].is_dir() and not running else "disabled")
        count = sum(self._accepted_counts().values())
        self.reports_menu.entryconfigure(self.REPORT_ITEMS["accepted"],
                                         label=f"Accepted problems ({count})..." if count else "Accepted problems...",
                                         state="normal" if count and not running else "disabled")

    def _accepted_counts(self):
        text = self.report_dir.get().strip()
        return history.accepted_counts(Path(text)) if text else {}

    def _show_accepted(self) -> None:
        """A small window: the accepted problems per check, each with Clear, and Clear all."""
        from tkinter import Toplevel

        text = self.report_dir.get().strip()
        if not text:
            return
        report_dir = Path(text)
        dialog = Toplevel(self.root)
        dialog.title("Accepted problems")
        dialog.transient(self.root)
        frame = ttk.Frame(dialog, padding=12)
        frame.grid(sticky="nsew")

        def fill() -> None:
            for child in frame.winfo_children():
                child.destroy()
            counts = history.accepted_counts(report_dir)
            ttk.Label(frame, text="These places were marked Accept (not a problem) in the reports.\n"
                                  "They are hidden in the next reports. Clear = show them again.",
                      justify="left").grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))
            for row, (name, count) in enumerate(sorted(counts.items()), start=1):
                ttk.Label(frame, text=name).grid(row=row, column=0, sticky="w")
                ttk.Label(frame, text=f"{count} places").grid(row=row, column=1, sticky="e", padx=12)
                ttk.Button(frame, text="Clear", command=lambda n=name: clear(n)).grid(row=row, column=2, pady=1)
            last = len(counts) + 1
            buttons = ttk.Frame(frame)
            buttons.grid(row=last, column=0, columnspan=3, sticky="e", pady=(10, 0))
            ttk.Button(buttons, text="Clear all", command=lambda: clear(None),
                       state="normal" if counts else "disabled").grid(row=0, column=0)
            ttk.Button(buttons, text="Close", command=dialog.destroy).grid(row=0, column=1, padx=(6, 0))
            self._refresh_buttons()

        def clear(name) -> None:
            what = f"all accepted places of {name}" if name else "ALL accepted places of all checks"
            if messagebox.askyesno(TITLE, f"Show {what} again in the next reports?", parent=dialog):
                history.clear_accepted(report_dir, name)
                fill()

        fill()

    def _open(self) -> None:
        paths = self._report_paths()
        if paths and paths[0].is_file():
            if hasattr(os, "startfile"):
                os.startfile(paths[0])  # the default browser on Windows
            else:
                webbrowser.open(paths[0].as_uri())

    def _open_folder(self) -> None:
        paths = self._report_paths()
        if paths and paths[1].is_dir():
            if hasattr(os, "startfile"):
                os.startfile(paths[1])  # Explorer
            else:
                webbrowser.open(paths[1].as_uri())


# Windows key codes of the letter keys, the same in every keyboard layout.
_CLIPBOARD_KEYS = {86: "<<Paste>>", 67: "<<Copy>>", 88: "<<Cut>>", 65: "<<SelectAll>>"}  # V C X A


def fix_clipboard_keys(root) -> None:
    """Ctrl+V, C, X, A in the text fields also with a non-Latin keyboard layout.

    Tk binds Ctrl+V to the letter "v"; with a Cyrillic layout the same key gives "м" and nothing happens. A binding
    on any Ctrl+key of the class looks at the key code instead. With a Latin layout Tk's own, more exact binding
    (<Control-v>) wins, so nothing is done twice.
    """
    def on_key(event) -> str | None:
        action = _CLIPBOARD_KEYS.get(event.keycode)
        if action is None or (event.keysym.isascii() and event.keysym.lower() in "vcxa"):
            return None
        if action == "<<SelectAll>>":
            event.widget.select_range(0, "end")
            event.widget.icursor("end")
        else:
            event.widget.event_generate(action)
        return "break"

    for widget_class in ("TEntry", "TCombobox", "Entry"):
        root.bind_class(widget_class, "<Control-KeyPress>", on_key, add="+")


def _quietly(function, *args):
    """Talking to the site must never stop the window: any error = no answer."""
    try:
        return function(*args)
    except Exception:
        return None


def ask_key(parent, current: str = "") -> str:
    """A small dialog for the key; "" = cancelled. Any key is accepted (the site gives unknown keys the role user)."""
    from tkinter import Toplevel

    dialog = Toplevel(parent)
    dialog.title(f"{TITLE}: key")
    dialog.resizable(False, False)
    frame = ttk.Frame(dialog, padding=14)
    frame.grid(sticky="nsew")
    ttk.Label(frame, text="Type or paste your key (for example SCK-7K2M-9QXD-4HNP-R8TW).\n"
                          "You get a key at scripturechecker.org.", justify="left").grid(
        row=0, column=0, columnspan=3, sticky="w")
    value = StringVar(value=current)
    entry = ttk.Entry(frame, textvariable=value, width=40)
    entry.grid(row=1, column=0, columnspan=3, sticky="ew", pady=8)
    result = {"key": ""}

    def ok(_event=None) -> None:
        key = access.clean_key(value.get())
        if not key:
            messagebox.showerror(TITLE, "Type your key.", parent=dialog)
            return
        result["key"] = key
        dialog.destroy()

    ttk.Button(frame, text="Get a key", command=lambda: webbrowser.open(access.SITE)).grid(row=2, column=0, sticky="w")
    ttk.Button(frame, text="OK", command=ok).grid(row=2, column=1, sticky="e", padx=(0, 6))
    ttk.Button(frame, text="Cancel", command=dialog.destroy).grid(row=2, column=2, sticky="e")
    frame.columnconfigure(0, weight=1)
    entry.bind("<Return>", ok)
    dialog.bind("<Escape>", lambda _event: dialog.destroy())
    if parent.winfo_viewable():
        dialog.transient(parent)
    dialog.grab_set()
    entry.focus_set()
    parent.wait_window(dialog)
    return result["key"]


class BookPicker(ttk.LabelFrame):
    """The books of the project, like the Paratext Books dialog: group buttons on the left, books on the right.

    A click on a book selects or clears it. A group button selects only that group when every book is selected
    (the start), adds the group otherwise, and clears the group when all its books are selected.
    """

    ROWS = 12
    GROUPS = (("Old Testament", OLD_TESTAMENT), ("New Testament", NEW_TESTAMENT),
              ("Deuterocanon", DEUTEROCANON), ("Extra material", EXTRA_MATERIAL))
    ON, OFF = ("#0a64c8", "white"), ("white", "black")  # background, text

    def __init__(self, parent) -> None:
        super().__init__(parent, text="Books", padding=8)
        self.columnconfigure(1, weight=1)
        self.books: list[tuple[str, str]] = []
        self.selected: set[str] = set()
        self.labels: dict[str, Label] = {}
        side = ttk.Frame(self)
        side.grid(row=0, column=0, sticky="nw", padx=(0, 8))
        self.all_button = Button(side, text="All books", width=16, command=self._select_all)
        self.all_button.grid(row=0, column=0, sticky="ew", pady=1)
        self.group_buttons: list[tuple[Button, frozenset[str]]] = []
        for row, (title, codes) in enumerate(self.GROUPS, start=1):
            button = Button(side, text=title, width=16, command=lambda c=codes: self._toggle_group(c))
            button.grid(row=row, column=0, sticky="ew", pady=1)
            self.group_buttons.append((button, codes))
        Button(side, text="Deselect all", width=16, command=self._clear).grid(
            row=len(self.GROUPS) + 1, column=0, sticky="ew", pady=(10, 1))
        self.book_area = Frame(self, background="white", relief="sunken", borderwidth=1)
        self.book_area.grid(row=0, column=1, sticky="nsew")
        self.count = StringVar()
        ttk.Label(self, textvariable=self.count, foreground="gray").grid(row=1, column=1, sticky="w", pady=(4, 0))
        self._show()

    def set_books(self, books: list[tuple[str, str]]) -> None:
        """New project: show its books, all selected."""
        for label in self.labels.values():
            label.destroy()
        self.labels.clear()
        self.books = books
        for index, (code, name) in enumerate(books):
            text = f"{code}  {name}" if name else code
            label = Label(self.book_area, text=text, anchor="w", width=18, padx=4, cursor="hand2")
            label.grid(row=index % self.ROWS, column=index // self.ROWS, sticky="w")
            label.bind("<Button-1>", lambda _event, c=code: self._toggle(c))
            self.labels[code] = label
        self.selected = set(self.codes())
        self._show()

    def codes(self) -> list[str]:
        return [code for code, _ in self.books]

    def all_selected(self) -> bool:
        return self.selected == set(self.codes())

    def selected_codes(self) -> list[str]:
        return [code for code in self.codes() if code in self.selected]

    def _toggle(self, code: str) -> None:
        self.selected ^= {code}
        self._show()

    def _toggle_group(self, group: frozenset[str]) -> None:
        present = group & set(self.codes())
        if not present:
            return
        if self.all_selected():
            self.selected = set(present)
        elif present <= self.selected:
            self.selected -= present
        else:
            self.selected |= present
        self._show()

    def _select_all(self) -> None:
        self.selected = set(self.codes())
        self._show()

    def _clear(self) -> None:
        self.selected = set()
        self._show()

    def _show(self) -> None:
        for code, label in self.labels.items():
            background, foreground = self.ON if code in self.selected else self.OFF
            label.configure(background=background, foreground=foreground)
        codes = set(self.codes())
        everything = bool(codes) and self.all_selected()
        self.all_button.configure(relief="sunken" if everything else "raised")
        for button, group in self.group_buttons:
            present = group & codes
            pressed = bool(present) and present <= self.selected and not everything
            button.configure(state="normal" if present else "disabled", relief="sunken" if pressed else "raised")
        if codes:
            self.count.set(f"{len(self.selected)} of {len(codes)} books selected. "
                           "Click a book to select or clear it.")
        else:
            self.count.set("Choose a project to see its books.")


class _Fold(ttk.Frame):
    """A folded group of checks: "▸ Poetry (1/2)" on the left, a box on the right that selects all of them
    (it shows a dash when only some are selected). A click on the title shows or hides the list."""

    def __init__(self, parent, title: str, names: tuple[str, ...], set_checks, color: str = "") -> None:
        super().__init__(parent)
        self.title, self.names, self.set_checks = title, names, set_checks
        self.columnconfigure(0, weight=1)
        self.toggle = ttk.Label(self, cursor="hand2", foreground=color or FOLD_COLOR)
        self.toggle.grid(row=0, column=0, sticky="w")
        self.toggle.bind("<Button-1>", lambda _: self.flip())
        self.var = BooleanVar(value=False)
        self.box = ttk.Checkbutton(self, variable=self.var, command=lambda: self.set_checks(self.names, self.var.get()))
        self.box.grid(row=0, column=1, sticky="e")
        _Tooltip(self.box, "Select or clear all checks of this list")
        self.body = ttk.Frame(self, padding=(12, 0, 0, 2))
        _Tooltip(self.toggle, f"{title}: fix the problems in this order, from 1 down" if len(names) > 1
                 else f"{title}: click to see the check")
        self.open = False
        self.chosen = 0

    def flip(self) -> None:
        self.open = not self.open
        if self.open:
            self.body.grid(row=1, column=0, columnspan=2, sticky="ew")
        else:
            self.body.grid_remove()
        self.show(self.chosen)

    def show(self, chosen: int) -> None:
        self.chosen = chosen
        arrow = "▾" if self.open else "▸"
        self.toggle.configure(text=f"{arrow} {self.title} ({chosen}/{len(self.names)})")
        self.var.set(chosen == len(self.names))
        self.box.state(["alternate"] if 0 < chosen < len(self.names) else ["!alternate"])


class _Tooltip:
    """The description of a check, shown while the mouse is over its name."""

    def __init__(self, widget, text: str) -> None:
        self.widget, self.text, self.window = widget, text, None
        if text:
            widget.bind("<Enter>", self._show)
            widget.bind("<Leave>", self._hide)

    def _show(self, _event) -> None:
        from tkinter import Label, Toplevel

        x = self.widget.winfo_rootx() + 20
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 2
        self.window = Toplevel(self.widget)
        self.window.wm_overrideredirect(True)
        self.window.wm_geometry(f"+{x}+{y}")
        Label(self.window, text=self.text, wraplength=420, justify="left", background="#ffffe0",
              relief="solid", borderwidth=1, padx=6, pady=4).pack()

    def _hide(self, _event) -> None:
        if self.window:
            self.window.destroy()
            self.window = None


def main() -> None:
    if getattr(sys, "frozen", False):
        # Programs opened from the window (the browser by "Open report") inherit the environment of the exe. Without
        # this, a report link that the browser opens later starts checker.exe as a part of this run, whose temporary
        # folder is gone by then: "Failed to load Python DLL". PyInstaller 6.10+ reads this variable.
        os.environ["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        remove_old(Path(sys.executable))  # the exe that an update replaced
        # Just after an update the old process may still be closing: try again a little later.
        threading.Timer(10, remove_old, args=(Path(sys.executable),)).start()
    root = Tk()
    if ICON.is_file():
        try:
            root.iconbitmap(default=str(ICON))  # also for the dialogs of the window
        except Exception:  # not Windows: .ico is not supported, keep the default icon
            pass
    # Links in the reports (MAT 5:3) open the verse in Paratext through this program: register it (again, if it moved).
    register_links()
    fix_clipboard_keys(root)
    # The window does not start without a key (the command line needs none).
    if not access.load_key_state():
        root.withdraw()
        key = ask_key(root)
        if not key:
            root.destroy()
            return
        try:
            access.save_key(key)
        except OSError as error:
            messagebox.showerror(TITLE, f"The key could not be saved:\n\n{error}")
            root.destroy()
            return
        root.deiconify()
    window = CheckerWindow(root)
    window.check_for_update()
    window.check_role()
    root.mainloop()


if __name__ == "__main__":
    main()
