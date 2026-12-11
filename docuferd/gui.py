"""DocuFeRD - Moderne GUI (tkinter/ttk).

SPDX-License-Identifier: MIT
Copyright (c) 2025 CHFDev - Christian Franke
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Callable

from docuferd import APP_NAME, __version__
from docuferd.core import (ImportResult, collect_pdfs, delete_index_rows,
                           find_duplicate_rows, import_many, read_index)
from docuferd.integrity import INTEGRITY_LOG_FILENAME, verify_integrity_log
from docuferd.update import RELEASES_PAGE_URL, UpdateInfo, check_for_update
from docuferd.validation import INVALID, NOT_APPLICABLE, NOT_CHECKED, VALID
from docuferd.viewers import open_invoice_viewer

# Zwei Farbpaletten: dunkel (Standard) und hell
DARK = {
    "name": "dunkel",
    "bg": "#0f1420",
    "panel": "#171e2e",
    "row_alt": "#1b2338",
    "row": "#0f1420",
    "accent": "#2f81f7",
    "accent_hover": "#4c93ff",
    "accent_disabled": "#274a80",
    "accent_disabled_fg": "#9fb6d4",
    "fg": "#e6edf3",
    "fg_dim": "#8b96a8",
    "heading_active": "#222c44",
    "selection_fg": "#ffffff",
    "green": "#3fb950",
    "red": "#f85149",
    "warn": "#d29922",
}

LIGHT = {
    "name": "hell",
    "bg": "#f6f8fa",
    "panel": "#ffffff",
    "row_alt": "#eef2f7",
    "row": "#ffffff",
    "accent": "#0969da",
    "accent_hover": "#218bff",
    "accent_disabled": "#a5c8f0",
    "accent_disabled_fg": "#eef4fb",
    "fg": "#1f2328",
    "fg_dim": "#57606a",
    "heading_active": "#dde4ec",
    "selection_fg": "#ffffff",
    "green": "#1a7f37",
    "red": "#cf222e",
    "warn": "#9a6700",
}

VALIDATION_LABELS = {
    VALID: "gültig (KoSIT)",
    INVALID: "ungültig",
    NOT_APPLICABLE: "nicht anwendbar",
    NOT_CHECKED: "nicht geprüft",
}


def validation_label(status: str) -> str:
    return VALIDATION_LABELS.get(status, status if status else "-")


COLUMNS = (
    ("Datum", 110, "w"),
    ("Rechnungssteller", 260, "w"),
    ("Rechnungsnummer", 150, "w"),
    ("Betrag", 110, "e"),
    ("Waehrung", 80, "center"),
    ("Profil", 150, "w"),
    ("Leistungszeitraum", 170, "w"),
    ("Validierung", 140, "w"),
    ("Archivdatei", 340, "w"),
)


class SortableTable(ttk.Frame):
    """Baumtabelle mit klicksortierbaren Spalten."""

    def __init__(self, master, rows_provider: Callable[[], list[ImportResult]],
                 on_open: Callable[[Path], None], palette: dict):
        super().__init__(master)
        self.rows_provider = rows_provider
        self.on_open = on_open
        self.P = palette
        self.sort_col: str | None = None
        self.sort_reverse = False

        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Docu.Treeview", background=self.P["row"],
                        fieldbackground=self.P["row"], foreground=self.P["fg"],
                        rowheight=30, borderwidth=0)
        style.map("Docu.Treeview",
                  background=[("selected", self.P["accent"])],
                  foreground=[("selected", self.P["selection_fg"])])
        style.configure("Docu.Treeview.Heading", background=self.P["panel"],
                        foreground=self.P["fg_dim"], borderwidth=0, padding=(8, 8))
        style.map("Docu.Treeview.Heading",
                  background=[("active", self.P["heading_active"])],
                  foreground=[("active", self.P["fg"])])

        cols = [c[0] for c in COLUMNS]
        self.tree = ttk.Treeview(self, columns=cols, show="headings",
                                 style="Docu.Treeview", selectmode="browse")
        for name, width, anchor in COLUMNS:
            self.tree.heading(name, text=name,
                              command=lambda n=name: self.sort_by(n))
            self.tree.column(name, width=width, anchor=anchor, stretch=True)

        vsb = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        self.tree.tag_configure("odd", background=self.P["row_alt"])
        self.tree.tag_configure("even", background=self.P["row"])
        self.tree.tag_configure("error", foreground=self.P["red"])
        self.tree.tag_configure("warn", foreground=self.P["warn"])
        self.tree.bind("<Double-1>", self._on_double)
        self.tree.bind("<Return>", self._on_double)

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        results = self.rows_provider()
        ordered = list(results)
        if self.sort_col:
            ordered.sort(key=self._sort_key, reverse=self.sort_reverse)
        for i, res in enumerate(ordered):
            m = res.meta
            values = (
                m.issue_date if m else "-",
                m.seller if m else "-",
                m.number if m else "-",
                m.total if m else "-",
                m.currency if m else "-",
                m.profile if m else "-",
                m.period if m else "-",
                validation_label(res.validation_status),
                str(res.archived_to) if res.archived_to else "-",
            )
            if not res.ok:
                tag = "error"
            elif res.validation_status == INVALID:
                tag = "warn"
            else:
                tag = "even" if i % 2 == 0 else "odd"
            self.tree.insert("", "end", values=values, tags=(tag,))

    def _sort_key(self, res: ImportResult):
        m = res.meta
        col = self.sort_col
        if col == "Datum":
            return m.date_key if m else "0"
        if col == "Betrag":
            try:
                return float(m.total.replace(",", ".")) if m and m.total else 0.0
            except ValueError:
                return 0.0
        idx = [c[0] for c in COLUMNS].index(col)
        values = (
            m.issue_date if m else "",
            m.seller if m else "",
            m.number if m else "",
            m.total if m else "",
            m.currency if m else "",
            m.profile if m else "",
            m.period if m else "",
            validation_label(res.validation_status),
            str(res.archived_to) if res.archived_to else "",
        )
        return str(values[idx]).lower()

    def sort_by(self, col: str):
        if self.sort_col == col:
            self.sort_reverse = not self.sort_reverse
        else:
            self.sort_col = col
            self.sort_reverse = col in ("Datum", "Betrag")
        for name, _, _ in COLUMNS:
            arrow = ""
            if name == self.sort_col:
                arrow = "  \u25be" if self.sort_reverse else "  \u25b4"
            self.tree.heading(name, text=name + arrow)
        self.refresh()

    def _on_double(self, _event):
        sel = self.tree.selection()
        if not sel:
            return
        idx = self.tree.index(sel[0])
        results = self.rows_provider()
        if self.sort_col:
            results = sorted(results, key=self._sort_key, reverse=self.sort_reverse)
        if 0 <= idx < len(results) and results[idx].ok:
            self.on_open(results[idx].archived_to or results[idx].pdf)


class ArchiveOverview(tk.Toplevel):
    """Übersicht aller importierten E-Rechnungen aus der Archiv-Indexdatei.

    Zeigt die Zeilen der index.csv an; Doppelklick (oder Enter) öffnet die
    integrierte Rechnungsansicht (PDF- und XML-Viewer im Programm);
    'Extern öffnen' übergibt die Datei an das Standardprogramm.
    """

    COLUMNS = (
        ("Datum", 100, "w"),
        ("Rechnungssteller", 220, "w"),
        ("Rechnungsnummer", 130, "w"),
        ("Betrag", 100, "e"),
        ("Waehrung", 70, "center"),
        ("Profil", 130, "w"),
        ("Leistungszeitraum", 150, "w"),
        ("Validierung", 130, "w"),
        ("Archivdatei", 320, "w"),
    )

    def __init__(self, app: "DocuFeRDApp", rows: list[dict],
                 on_open: Callable[[Path], None]):
        P = app.P
        super().__init__(app)
        self.title(f"{APP_NAME} - Übersicht aller importierten E-Rechnungen")
        self.configure(bg=P["bg"])
        self.transient(app)
        self.geometry("1240x640")
        self.minsize(900, 400)

        self.app = app
        self.archive_root = app.archive_root
        self.rows = rows
        self.filtered = list(rows)
        self.on_open = on_open
        self.sort_col: str | None = None
        self.sort_reverse = False
        self.dup_ids: set[int] = set()  # id() der Zeilen-Dicts mit Duplikat
        self._maximized = False
        self._prev_geometry = "1240x640"

        head = ttk.Frame(self)
        head.pack(fill="x", padx=16, pady=(14, 6))
        ttk.Label(head, text="Importierte E-Rechnungen",
                  style="Title.TLabel").pack(side="left")
        self.count_lbl = ttk.Label(head, text="", style="Sub.TLabel")
        self.count_lbl.pack(side="left", padx=(14, 0))

        # Fenstersteuerung: Da transient()-Fenster unter Windows keine
        # Maximieren-Schaltfläche in der Titelleiste haben, gibt es sie hier.
        win_btns = ttk.Frame(head)
        win_btns.pack(side="right")
        self.btn_maximize = ttk.Button(win_btns, text="Maximieren",
                                       style="Ghost.TButton",
                                       command=self.toggle_maximize)
        self.btn_maximize.pack(side="left")
        ttk.Button(win_btns, text="Fenster anordnen", style="Ghost.TButton",
                   command=self.arrange_windows).pack(side="left", padx=(8, 0))
        self.bind("<F11>", lambda _e: self.toggle_maximize())

        search_row = ttk.Frame(self)
        search_row.pack(fill="x", padx=16, pady=(0, 8))
        ttk.Label(search_row, text="Suchen:", style="Sub.TLabel").pack(side="left")
        self.var_search = tk.StringVar()
        self.var_search.trace_add("write", lambda *_: self._apply_filter())
        ttk.Entry(search_row, textvariable=self.var_search,
                  width=40).pack(side="left", padx=(8, 0))
        self.var_only_dups = tk.BooleanVar(value=False)
        self.var_only_dups.trace_add("write", lambda *_: self._apply_filter())
        ttk.Checkbutton(search_row, text="Nur Duplikate anzeigen",
                        variable=self.var_only_dups,
                        style="Sub.TLabel").pack(side="left", padx=(18, 0))

        wrap = ttk.Frame(self, style="Panel.TFrame", padding=1)
        wrap.pack(fill="both", expand=True, padx=16)
        cols = [c[0] for c in self.COLUMNS]
        self.tree = ttk.Treeview(wrap, columns=cols, show="headings",
                                 style="Docu.Treeview", selectmode="extended")
        for name, width, anchor in self.COLUMNS:
            self.tree.heading(name, text=name,
                              command=lambda n=name: self.sort_by(n))
            self.tree.column(name, width=width, anchor=anchor, stretch=True)
        vsb = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True, padx=8, pady=8)
        vsb.pack(side="right", fill="y", pady=8)

        bottom = ttk.Frame(self)
        bottom.pack(fill="x", padx=16, pady=(6, 14))
        ttk.Label(bottom, text="Mehrfachauswahl mit Strg/Umschalt; "
                               "Doppelklick öffnet die Rechnungsansicht "
                               "(PDF und XML im Programm).",
                  style="Sub.TLabel").pack(side="left")
        ttk.Button(bottom, text="Duplikate suchen", style="Ghost.TButton",
                   command=self.search_duplicates).pack(side="right")
        self.btn_check_integrity = ttk.Button(bottom, text="Integrität prüfen",
                                              style="Ghost.TButton",
                                              command=self.check_integrity)
        self.btn_check_integrity.pack(side="right", padx=(0, 8))
        self.btn_delete = ttk.Button(bottom, text="Auswahl löschen",
                                     style="Ghost.TButton",
                                     command=self.delete_selected)
        self.btn_delete.pack(side="right", padx=(0, 8))
        ttk.Button(bottom, text="Extern öffnen", style="Ghost.TButton",
                   command=lambda: self._open_selected(extern=True)
                   ).pack(side="right", padx=(0, 8))
        ttk.Button(bottom, text="Anzeigen", style="Primary.TButton",
                   command=self._open_selected).pack(side="right", padx=(0, 8))
        ttk.Button(bottom, text="Schließen", style="Ghost.TButton",
                   command=self.destroy).pack(side="right", padx=(0, 8))

        self.tree.tag_configure("odd", background=P["row_alt"])
        self.tree.tag_configure("even", background=P["row"])
        self.tree.tag_configure("dup", foreground=P["warn"])
        self.tree.bind("<Double-1>", self._open_selected)
        self.tree.bind("<Return>", self._open_selected)
        self.bind("<Escape>", lambda _e: self.destroy())

        self._refresh()
        self._center()

    def _center(self):
        self.update_idletasks()
        w, h = 1240, 640
        x = self.master.winfo_rootx() + (self.master.winfo_width() - w) // 2
        y = self.master.winfo_rooty() + (self.master.winfo_height() - h) // 3
        self.geometry(f"+{max(x, 0)}+{max(y, 0)}")

    @staticmethod
    def _workarea() -> tuple[int, int, int, int]:
        """Arbeitsfläche des Bildschirms (ohne Taskleiste) als (x, y, Breite, Höhe)."""
        try:
            import ctypes
            from ctypes import wintypes

            rect = wintypes.RECT()
            # SPI_GETWORKAREA = 0x0030
            if ctypes.windll.user32.SystemParametersInfoW(
                    0x0030, 0, ctypes.byref(rect), 0):
                return (rect.left, rect.top,
                        rect.right - rect.left, rect.bottom - rect.top)
        except Exception:
            pass
        return 0, 0, 0, 0

    def toggle_maximize(self):
        """Schaltet zwischen Vollbild-Arbeitsfläche und vorheriger Größe um."""
        if self._maximized:
            self.geometry(self._prev_geometry)
            self._maximized = False
            self.btn_maximize.config(text="Maximieren")
        else:
            self._prev_geometry = self.geometry()
            x, y, w, h = self._workarea_or_screen()
            self.geometry(f"{w}x{h}+{x}+{y}")
            self._maximized = True
            self.btn_maximize.config(text="Wiederherstellen")

    def arrange_windows(self):
        """Ordnet Hauptfenster und Übersicht automatisch nebeneinander an."""
        x, y, w, h = self._workarea_or_screen()
        gap = 8
        half = w // 2
        main = self.master
        main.geometry(f"{half - gap}x{h}+{x}+{y}")
        self.geometry(f"{w - half - gap}x{h}+{x + half + gap}+{y}")
        self._maximized = False
        self.btn_maximize.config(text="Maximieren")
        main.update_idletasks()
        self.lift()

    def _workarea_or_screen(self) -> tuple[int, int, int, int]:
        x, y, w, h = self._workarea()
        if w <= 0 or h <= 0:
            x, y = 0, 0
            w = self.winfo_screenwidth()
            h = self.winfo_screenheight()
        return x, y, w, h

    def _apply_filter(self):
        term = self.var_search.get().strip().lower()
        rows = self.rows
        if term:
            rows = [
                r for r in rows
                if any(term in str(v).lower() for v in r.values())
            ]
        if self.var_only_dups.get():
            rows = [r for r in rows if id(r) in self.dup_ids]
        self.filtered = list(rows)
        self._refresh()

    def _refresh(self):
        self.tree.delete(*self.tree.get_children())
        rows = self._ordered_rows()
        for i, row in enumerate(rows):
            values = tuple(
                validation_label(row.get(name, ""))
                if name == "Validierung" else row.get(name, "")
                for name, _, _ in self.COLUMNS
            )
            if id(row) in self.dup_ids:
                tag = "dup"
            else:
                tag = "even" if i % 2 == 0 else "odd"
            self.tree.insert("", "end", values=values, tags=(tag,))
        dups = len(self.dup_ids)
        dup_text = f", {dups} Duplikat(e) markiert" if dups else ""
        self.count_lbl.config(
            text=f"{len(rows)} von {len(self.rows)} Rechnungen{dup_text}")

    def _ordered_rows(self) -> list[dict]:
        """Zeilen in der aktuell angezeigten Reihenfolge (Filter + Sortierung)."""
        rows = list(self.filtered)
        if self.sort_col:
            rows.sort(key=self._sort_key, reverse=self.sort_reverse)
        return rows

    def _sort_key(self, row: dict):
        col = self.sort_col
        if col == "Betrag":
            try:
                return float(str(row.get(col, "")).replace(",", "."))
            except ValueError:
                return 0.0
        return str(row.get(col, "")).lower()

    def sort_by(self, col: str):
        if self.sort_col == col:
            self.sort_reverse = not self.sort_reverse
        else:
            self.sort_col = col
            self.sort_reverse = col in ("Datum", "Betrag")
        for name, _, _ in self.COLUMNS:
            arrow = ""
            if name == self.sort_col:
                arrow = "  \u25be" if self.sort_reverse else "  \u25b4"
            self.tree.heading(name, text=name + arrow)
        self._refresh()

    def check_integrity(self):
        """Prüft die Hash-Kette des Integritätsprotokolls (Prüfnachweis)."""
        self.btn_check_integrity.state(["disabled"])
        def worker():
            try:
                ok, problems = verify_integrity_log(self.archive_root)
            except Exception as exc:
                ok, problems = False, [str(exc)]
            self.after(0, lambda: self._integrity_checked(ok, problems))
        threading.Thread(target=worker, daemon=True).start()

    def _integrity_checked(self, ok: bool, problems: list[str]):
        self.btn_check_integrity.state(["!disabled"])
        log_path = self.archive_root / INTEGRITY_LOG_FILENAME
        if not log_path.exists():
            messagebox.showinfo(
                APP_NAME,
                "Noch kein Integritätsprotokoll vorhanden.\n"
                f"({log_path})\n\nDas Protokoll wird beim Archivieren "
                "jeder Rechnung angelegt.")
            return
        if ok:
            messagebox.showinfo(
                APP_NAME,
                "Integritätsprotokoll ist intakt.\n\n"
                f"({log_path})\n"
                "Alle Hashwerte und die Hash-Kette sind in Ordnung.")
            return
        messagebox.showerror(
            APP_NAME,
            "Integritätsprotokoll NICHT intakt!\n\n"
            + "\n".join(problems[:10])
            + ("\n..." if len(problems) > 10 else ""))

    def _open_selected(self, _event=None, extern: bool = False):
        rows = self._ordered_rows()
        sel = self.tree.selection()
        if not sel:
            return
        idx = self.tree.index(sel[0])
        if 0 <= idx < len(rows):
            self.on_open(rows[idx], extern=extern)

    def _selected_rows(self) -> list[dict]:
        """Alle gerade markierten Zeilen in Anzeigereihenfolge."""
        rows = self._ordered_rows()
        selected = []
        for item in self.tree.selection():
            idx = self.tree.index(item)
            if 0 <= idx < len(rows):
                selected.append(rows[idx])
        return selected

    # ------------------------------------------------------------------
    def search_duplicates(self):
        """Markiert alle Zeilen, die dieselbe Rechnung doppelt enthalten."""
        dup_indices = find_duplicate_rows(self.rows)
        self.dup_ids = {id(self.rows[i]) for i in dup_indices}
        if self.var_only_dups.get():
            self._apply_filter()
        else:
            self._refresh()
        if dup_indices:
            messagebox.showinfo(
                APP_NAME,
                f"{len(dup_indices)} Eintrag(e) sind Duplikate "
                "(gleiche Kombination aus Datum, Rechnungssteller,\n"
                "Rechnungsnummer und Betrag) und sind orange markiert.\n"
                "Über 'Nur Duplikate anzeigen' lassen sie sich allein "
                "auflisten.")
        else:
            messagebox.showinfo(
                APP_NAME, "Keine Duplikate gefunden.")

    def delete_selected(self):
        """Löscht die markierten Rechnungen aus Index und Archiv."""
        if not self.rows:
            return
        selected = self._selected_rows()
        if not selected:
            messagebox.showinfo(
                APP_NAME,
                "Bitte wählen Sie zuerst eine oder mehrere Zeilen aus "
                "(Mehrfachauswahl mit Strg/Umschalt).")
            return
        if not messagebox.askyesno(
                APP_NAME,
                f"{len(selected)} Rechnung(en) endgültig löschen?\n\n"
                "Es werden die Indexeinträge sowie die archivierten PDF- "
                "und XML-Dateien entfernt.\n"
                "Die Originaldateien am ursprünglichen Ort bleiben erhalten.\n"
                "Diese Aktion kann nicht rückgängig gemacht werden."):
            return

        rows_to_delete = list(selected)
        self.btn_delete.state(["disabled"])

        def worker():
            try:
                deleted, errors = delete_index_rows(
                    self.archive_root, rows_to_delete)
            except Exception as exc:
                deleted, errors = 0, [str(exc)]
            self.after(0, lambda: self._delete_done(rows_to_delete,
                                                    deleted, errors))

        threading.Thread(target=worker, daemon=True).start()

    def _delete_done(self, rows_to_delete: list[dict], deleted: int,
                     errors: list[str]):
        self.btn_delete.state(["!disabled"])
        removed_ids = {id(r) for r in rows_to_delete}
        self.rows = [r for r in self.rows if id(r) not in removed_ids]
        self.dup_ids = {i for i in self.dup_ids if i not in removed_ids}
        self._apply_filter()
        if errors:
            messagebox.showwarning(
                APP_NAME,
                f"{deleted} Eintrag(e) gelöscht, aber einige Dateien konnten "
                "nicht entfernt werden:\n\n" + "\n".join(errors[:10]))
        else:
            messagebox.showinfo(
                APP_NAME, f"{deleted} Rechnung(en) gelöscht.")


class DocuFeRDApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"{APP_NAME} v{__version__} - ZUGFeRD / Factur-X / XRechnung")
        self.geometry("1240x760")
        self.minsize(980, 600)

        self.archive_root = Path(os.environ.get(
            "APPDATA", str(Path.home()))) / "DocuFeRD" / "Archiv"
        self.settings_path = self.archive_root / "einstellungen.txt"
        self._theme_name, self._archive_text = self._load_settings()
        self.P = LIGHT if self._theme_name == "hell" else DARK
        self.results: list[ImportResult] = []
        self._busy = False
        self._update_info: UpdateInfo | None = None

        icon = self._find_icon()
        if icon:
            try:
                self.iconbitmap(str(icon))
            except Exception:
                pass

        self._apply_theme(rebuild=True)
        # Update-Prüfung nach dem Start im Hintergrund anstoßen
        self.after(1500, self._check_update_silent)

    # ------------------------------------------------------------------
    # Theme
    def _apply_theme(self, rebuild: bool = False):
        """Wendet die aktuelle Palette an; rebuild baut die Oberfläche neu."""
        self.configure(bg=self.P["bg"])
        self._build_styles()
        if rebuild:
            for child in self.winfo_children():
                if isinstance(child, tk.Toplevel):
                    continue
                child.destroy()
            self._build_layout()
            self.table.refresh()
            self._update_stats()
            self._refresh_update_button()

    def toggle_theme(self):
        self.P = LIGHT if self.P["name"] == "dunkel" else DARK
        self._theme_name = self.P["name"]
        self._save_settings()
        self._apply_theme(rebuild=True)

    def _build_styles(self):
        P = self.P
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(".", background=P["bg"], foreground=P["fg"],
                        font=("Segoe UI", 10))
        style.configure("TFrame", background=P["bg"])
        style.configure("Panel.TFrame", background=P["panel"])
        style.configure("Title.TLabel", background=P["bg"], foreground=P["fg"],
                        font=("Segoe UI Semibold", 20))
        style.configure("Sub.TLabel", background=P["bg"], foreground=P["fg_dim"],
                        font=("Segoe UI", 10))
        style.configure("Head.TLabel", background=P["panel"], foreground=P["fg_dim"],
                        font=("Segoe UI Semibold", 10))
        style.configure("Stat.TLabel", background=P["panel"], foreground=P["fg"],
                        font=("Segoe UI Semibold", 16))
        style.configure("Primary.TButton", background=P["accent"],
                        foreground=P["selection_fg"], borderwidth=0,
                        focusthickness=0, padding=(18, 10),
                        font=("Segoe UI Semibold", 10))
        style.map("Primary.TButton",
                  background=[("active", P["accent_hover"]),
                              ("disabled", P["accent_disabled"])],
                  foreground=[("disabled", P["accent_disabled_fg"])])
        style.configure("Ghost.TButton", background=P["panel"], foreground=P["fg"],
                        borderwidth=0, focusthickness=0, padding=(14, 10))
        style.map("Ghost.TButton", background=[("active", P["heading_active"])])
        style.configure("Horizontal.TProgressbar", background=P["accent"],
                        troughcolor=P["panel"], borderwidth=0, thickness=6)

    def _build_layout(self):
        P = self.P
        # Kopfzeile
        header = ttk.Frame(self)
        header.pack(fill="x", padx=24, pady=(20, 8))
        left = ttk.Frame(header)
        left.pack(side="left")
        ttk.Label(left, text=f"{APP_NAME}", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            left,
            text="ZUGFeRD / Factur-X / XRechnung aus PDF extrahieren, "
                 "chronologisch archivieren  -  CHFDev - Christian Franke",
            style="Sub.TLabel",
        ).pack(anchor="w", pady=(2, 0))

        right = ttk.Frame(header)
        right.pack(side="right", anchor="n")
        self.btn_folder = ttk.Button(right, text="Ordner importieren",
                                     style="Primary.TButton",
                                     command=self.import_folder)
        self.btn_folder.pack(side="left", padx=(0, 8))
        self.btn_files = ttk.Button(right, text="PDF-Dateien ...",
                                    style="Ghost.TButton",
                                    command=self.import_files)
        self.btn_files.pack(side="left", padx=(0, 8))
        self.btn_open = ttk.Button(right, text="Archiv öffnen",
                                   style="Ghost.TButton",
                                   command=self.open_archive)
        self.btn_open.pack(side="left")
        self.btn_overview = ttk.Button(right, text="Übersicht",
                                       style="Ghost.TButton",
                                       command=self.show_overview)
        self.btn_overview.pack(side="left", padx=(8, 0))
        self.btn_clear = ttk.Button(right, text="Liste leeren",
                                    style="Ghost.TButton",
                                    command=self.clear_list)
        self.btn_clear.pack(side="left", padx=(8, 0))
        self.btn_update = ttk.Button(right, text="Update", style="Ghost.TButton",
                                     command=self.open_update_page,
                                     state="disabled")
        self.btn_update.pack(side="left", padx=(8, 0))
        self.btn_help = ttk.Button(right, text="Hilfe",
                                   style="Ghost.TButton",
                                   command=self.show_help)
        self.btn_help.pack(side="left", padx=(8, 0))
        self.btn_about = ttk.Button(right, text="Über",
                                    style="Ghost.TButton",
                                    command=self.show_about)
        self.btn_about.pack(side="left", padx=(8, 0))
        self.btn_theme = ttk.Button(
            right,
            text="Helles Design" if P["name"] == "dunkel" else "Dunkles Design",
            style="Ghost.TButton",
            command=self.toggle_theme,
        )
        self.btn_theme.pack(side="left", padx=(8, 0))

        # Einstellungsleiste
        opts = ttk.Frame(self)
        opts.pack(fill="x", padx=24, pady=(0, 10))
        self.var_copy = tk.BooleanVar(value=True)
        self.var_xml = tk.BooleanVar(value=True)
        ttk.Checkbutton(opts, text="PDF kopieren (sonst verschieben)",
                        variable=self.var_copy, style="Sub.TLabel").pack(side="left")
        ttk.Checkbutton(opts, text="XML mit speichern", variable=self.var_xml,
                        style="Sub.TLabel").pack(side="left", padx=(18, 0))
        self.lbl_archive = ttk.Label(
            opts, text=f"Archiv: {self._archive_text}", style="Sub.TLabel")
        self.lbl_archive.pack(side="right")
        ttk.Button(opts, text="Zielordner ...", style="Ghost.TButton",
                   command=self.choose_archive).pack(side="right", padx=(0, 10))

        # Statistik-Kacheln
        stats = ttk.Frame(self)
        stats.pack(fill="x", padx=24, pady=(0, 12))
        self.stat_cards = {}
        for key, label in (("ok", "Importiert"), ("fail", "Fehler"),
                           ("sum", "Summe (EUR)"), ("n", "Dateien")):
            card = ttk.Frame(stats, style="Panel.TFrame", padding=(16, 10))
            card.pack(side="left", padx=(0, 10))
            ttk.Label(card, text=label, style="Head.TLabel").pack(anchor="w")
            value = ttk.Label(card, text="0", style="Stat.TLabel")
            value.pack(anchor="w")
            self.stat_cards[key] = value

        # Tabelle
        table_wrap = ttk.Frame(self, style="Panel.TFrame", padding=1)
        table_wrap.pack(fill="both", expand=True, padx=24)
        self.table = SortableTable(table_wrap, lambda: self.results, self.open_pdf,
                                   self.P)
        self.table.pack(fill="both", expand=True, padx=8, pady=8)

        # Statusleiste
        bottom = ttk.Frame(self)
        bottom.pack(fill="x", padx=24, pady=(10, 14))
        self.progress = ttk.Progressbar(bottom, mode="determinate", length=240,
                                        style="Horizontal.TProgressbar")
        self.progress.pack(side="left")
        self.status = ttk.Label(bottom, text="Bereit - PDFs mit eingebetteter "
                                             "E-Rechnungs-XML importieren.",
                                style="Sub.TLabel")
        self.status.pack(side="left", padx=14)

    # ------------------------------------------------------------------
    def _find_icon(self) -> Path | None:
        candidates = []
        if getattr(sys, "frozen", False):
            base = Path(sys.executable).parent
            candidates += [base / "assets" / "docuferd.ico", base / "docuferd.ico"]
        else:
            base = Path(__file__).resolve().parent.parent
            candidates += [base / "assets" / "docuferd.ico"]
        for c in candidates:
            if c.exists():
                return c
        return None

    # ------------------------------------------------------------------
    def _dialog(self, title: str, width: int = 640) -> tuple[tk.Toplevel, ttk.Frame]:
        P = self.P
        dlg = tk.Toplevel(self)
        dlg.title(title)
        dlg.configure(bg=P["bg"])
        dlg.transient(self)
        dlg.grab_set()
        dlg.resizable(False, False)
        frame = ttk.Frame(dlg, style="Panel.TFrame", padding=(20, 16))
        frame.pack(fill="both", expand=True, padx=12, pady=12)
        dlg.geometry(f"{width}x1")
        close = ttk.Button(dlg, text="Schließen", style="Primary.TButton",
                           command=dlg.destroy)
        close.pack(pady=(0, 12))
        dlg.bind("<Escape>", lambda _e: dlg.destroy())
        return dlg, frame

    def show_help(self):
        P = self.P
        dlg, frame = self._dialog("DocuFeRD - Hilfe", 720)
        ttk.Label(frame, text="So funktioniert DocuFeRD",
                  style="Title.TLabel").pack(anchor="w", pady=(0, 4))
        sections = [
            ("E-Rechnungen importieren",
             "Klicken Sie auf 'Ordner importieren', um alle PDFs eines Ordners "
             "(inkl. Unterordner) zu prüfen, oder auf 'PDF-Dateien ...' für "
             "einzelne Dateien. DocuFeRD erkennt ZUGFeRD 1.0, ZUGFeRD 2.x / "
             "Factur-X und XRechnung (UBL)."),
            ("Was wird gelesen",
             "Aus der in der PDF eingebetteten E-Rechnungs-XML werden Datum, "
             "Rechnungssteller, Rechnungsnummer, Gesamtbetrag, Währung, Profil "
             "und Leistungszeitraum übernommen."),
            ("Chronologisches Archiv",
             "Jede erkannte Rechnung wird unter '<Zielordner>/<Jahr>/<Jahr-Monat>' "
             "als '<Datum>_<Rechnungssteller>_<Rechnungsnummer>.pdf' gespeichert. "
             "Die Original-PDF wird mitgespeichert (Kopie oder Verschieben, "
             "einstellbar), zusätzlich liegt die XML neben der PDF."),
            ("KoSIT-Validierung",
             "Beim Import wird die eingebettete E-Rechnungs-XML mit "
             "offiziellen Validatoren geprüft: zuerst mit dem KoSIT-Validator "
             "(Regelwerk XRechnung/EN 16931), bei ZUGFeRD 1.0/2.x und "
             "Factur-X-Profilen zusätzlich mit dem Mustangproject-Validator. "
             "Das Ergebnis steht in der Spalte 'Validierung': "
             "'gültig (KoSIT)', 'ungültig' (Zeile orange markiert), "
             "'nicht anwendbar' (vom Regelwerk nicht abgedeckt) oder "
             "'nicht geprüft'. Ungültige Rechnungen werden trotzdem "
             "archiviert, aber auffällig markiert."),
            ("Sortieren und Finden",
             "Klicken Sie auf einen Spaltenkopf der Tabelle, um nach Datum, "
             "Rechnungssteller, Betrag usw. zu sortieren. Doppelklick auf eine "
             "Zeile öffnet die integrierte Rechnungsansicht. Der Archivordner "
             "enthält zudem eine CSV-Indexdatei (index.csv) mit allen "
             "Metadaten."),
            ("Rechnungsansicht (PDF- und XML-Viewer)",
             "Doppelklick auf eine Rechnung (oder 'Anzeigen' in der "
             "Übersicht) öffnet sie direkt im Programm - ganz ohne externes "
             "Programm. Der Reiter 'PDF' zeigt das archivierte Belegbild mit "
             "Seitenblätterung, Zoom (auch Strg +/− und 'Seitenbreite') und "
             "Mausrad-Scrollen. Der Reiter 'XML' zeigt die E-Rechnungs-XML "
             "formatiert mit farbiger Hervorhebung und Suchfunktion (Enter "
             "sucht weiter). Die Ansicht ist rein lesend; über 'Extern "
             "öffnen' geben Sie die PDF bei Bedarf an ein Standardprogramm "
             "weiter."),
            ("Übersicht, Duplikate und Löschen",
             "Über den Button 'Übersicht' sehen Sie alle importierten "
             "Rechnungen aus der Archiv-Indexdatei. Mit Strg oder Umschalt "
             "können Sie mehrere Zeilen markieren und über 'Auswahl löschen' "
             "endgültig entfernen (Indexeintrag und archivierte PDF/XML; "
             "Originaldateien bleiben erhalten). 'Duplikate suchen' markiert "
             "doppelte Einträge (gleiche Kombination aus Datum, Steller, "
             "Nummer und Betrag) orange - über das Kontrollfeld lassen sich "
             "nur diese anzeigen."),
            ("Integritätsprotokoll",
             "Für jede archivierte Datei berechnet DocuFeRD einen SHA-256-"
             "Hashwert und legt ihn mit Zeitstempel und Dateiname im "
             "Archivordner unter 'integritaetsprotokoll.jsonl' ab. Das "
             "Protokoll wird nur-anhängend geführt und hash-verkettet: "
             "Jeder Eintrag verweist auf seinen Vorgänger, Löschungen "
             "werden als eigene Einträge festgehalten. Über 'Übersicht' -> "
             "'Integrität prüfen' lässt sich nachweisen, dass die "
             "protokollierten Einträge unverändert sind - Grundlage für "
             "den Integritätsnachweis bei einer Prüfung."),
            ("Design",
             "Über den Button 'Helles Design' / 'Dunkles Design' wechseln Sie "
             "das Erscheinungsbild. Die Auswahl wird gespeichert."),
            ("Einstellungen",
             "Über 'Zielordner ...' wählen Sie, wohin archiviert wird "
             "(Standard: %APPDATA%\\DocuFeRD\\Archiv). Die Auswahl wird "
             "gespeichert. PDFs ohne E-Rechnung werden übersprungen und in der "
             "Tabelle rot markiert - an den Dateien wird nichts geändert."),
        ]
        for head, text in sections:
            ttk.Label(frame, text=head, style="Head.TLabel").pack(anchor="w",
                                                                  pady=(12, 2))
            msg = ttk.Label(frame, text=text, style="Sub.TLabel", wraplength=660,
                            justify="left")
            msg.pack(anchor="w")
        self._center_dialog(dlg, 720)

    def show_about(self):
        P = self.P
        dlg, frame = self._dialog(f"Über {APP_NAME}", 560)
        icon = self._find_icon()
        if icon:
            try:
                png = icon.with_name("docuferd_512.png")
                src = png if png.exists() else icon
                img = tk.PhotoImage(file=str(src))
                if not png.exists():
                    img = img.subsample(8, 8)
                label = ttk.Label(frame, image=img, style="Panel.TLabel",
                                  background=P["panel"])
                label.image = img
                label.pack(pady=(0, 10))
            except Exception:
                pass
        ttk.Label(frame, text=f"{APP_NAME}  Version {__version__}",
                  style="Title.TLabel").pack(anchor="w")
        ttk.Label(frame, text="ZUGFeRD / Factur-X / XRechnung aus PDF "
                              "extrahieren und chronologisch archivieren.",
                  style="Sub.TLabel", wraplength=500,
                  justify="left").pack(anchor="w", pady=(4, 12))
        lines = [
            ("Entwickler", "CHFDev - Christian Franke"),
            ("Lizenz", "MIT License (siehe LICENSE) - freie Nutzung, "
                       "Veränderung und Weitergabe mit Urhebervermerk"),
            ("Urheberrecht", "Copyright (c) 2025 CHFDev - Christian Franke"),
            ("Bibliotheken", "pikepdf (MPL-2.0), Pillow (MIT-CMU), "
                             "Python/tkinter (PSF)"),
            ("Gewährleistung", "Die Software wird 'AS IS' ohne Gewährleistung "
                               "bereitgestellt."),
        ]
        for head, text in lines:
            ttk.Label(frame, text=head, style="Head.TLabel").pack(anchor="w")
            ttk.Label(frame, text=text, style="Sub.TLabel", wraplength=500,
                      justify="left").pack(anchor="w", pady=(0, 8))

        update_row = ttk.Frame(frame, style="Panel.TFrame")
        update_row.pack(fill="x", pady=(4, 0))
        result_lbl = ttk.Label(update_row, text="", style="Sub.TLabel",
                               wraplength=360, justify="left")
        result_lbl.pack(side="left", fill="x", expand=True)

        def search_updates():
            btn_update_search.config(state="disabled")
            result_lbl.config(text="Suche nach Updates ...")
            self.check_update_manual(
                on_done=lambda msg: (result_lbl.config(text=msg),
                                     btn_update_search.config(state="normal")))

        btn_update_search = ttk.Button(update_row, text="Nach Updates suchen",
                                       style="Ghost.TButton",
                                       command=search_updates)
        btn_update_search.pack(side="right", padx=(12, 0))

        self._center_dialog(dlg, 560)

    @staticmethod
    def _center_dialog(dlg: tk.Toplevel, width: int):
        dlg.update_idletasks()
        dlg.geometry(f"{width}x{dlg.winfo_reqheight()}")
        x = dlg.master.winfo_rootx() + (dlg.master.winfo_width() - width) // 2
        y = dlg.master.winfo_rooty() + (dlg.master.winfo_height()
                                        - dlg.winfo_reqheight()) // 2
        dlg.geometry(f"+{max(x, 0)}+{max(y, 0)}")

    # ------------------------------------------------------------------
    def _load_settings(self) -> tuple[str, Path]:
        """Liest Einstellungen; Rückgabe (Theme, Archivpfad)."""
        theme, archive = "dunkel", None
        try:
            if self.settings_path.exists():
                lines = [l.strip() for l in
                         self.settings_path.read_text(encoding="utf-8").splitlines()
                         if l.strip()]
                if lines:
                    archive = lines[0]
                if len(lines) > 1 and lines[1] in ("dunkel", "hell"):
                    theme = lines[1]
        except Exception:
            pass
        if archive:
            self.archive_root = Path(archive)
        return theme, self.archive_root

    def _save_settings(self):
        try:
            self.archive_root.mkdir(parents=True, exist_ok=True)
            self.settings_path.write_text(
                f"{self.archive_root}\n{self.P['name']}", encoding="utf-8")
        except Exception:
            pass

    def _set_busy(self, busy: bool):
        self._busy = busy
        for btn in (self.btn_folder, self.btn_files):
            btn.state(["disabled" if busy else "!disabled"])

    def import_files(self):
        if self._busy:
            return
        paths = filedialog.askopenfilenames(
            title="ZUGFeRD-PDFs auswählen",
            filetypes=[("PDF-Dateien", "*.pdf"), ("Alle Dateien", "*.*")],
        )
        if paths:
            self._run_import([Path(p) for p in paths])

    def import_folder(self):
        if self._busy:
            return
        folder = filedialog.askdirectory(title="Ordner mit ZUGFeRD-PDFs wählen")
        if not folder:
            return
        files = collect_pdfs(Path(folder), recursive=True)
        if not files:
            messagebox.showinfo(APP_NAME, "Keine PDF-Dateien im gewählten Ordner gefunden.")
            return
        self._run_import(files)

    def _run_import(self, files: list[Path]):
        self._set_busy(True)
        self.progress.config(maximum=len(files), value=0)
        self.status.config(text=f"Importiere {len(files)} Datei(en) ...")

        def worker():
            done = 0

            def progress_cb(_res):
                nonlocal done
                done += 1
                self.progress.config(value=done)

            results = import_many(files, self.archive_root,
                                  keep_xml=self.var_xml.get(),
                                  move_instead_of_copy=not self.var_copy.get(),
                                  progress_callback=progress_cb)
            self.after(0, lambda: self._import_done(results))

        threading.Thread(target=worker, daemon=True).start()

    def _import_done(self, results: list[ImportResult]):
        self.results.extend(results)
        self.table.refresh()
        self._update_stats()
        ok = sum(1 for r in results if r.ok and not r.skipped)
        skipped = sum(1 for r in results if r.skipped)
        fails = sum(1 for r in results if not r.ok)
        invalid = sum(1 for r in results
                      if r.ok and r.validation_status == INVALID)
        self.progress.config(value=self.progress["maximum"])
        msg = f"{ok} importiert"
        if invalid:
            msg += f", {invalid} KoSIT-Validierung fehlgeschlagen (orange)"
        if skipped:
            msg += f", {skipped} bereits vorhanden (übersprungen)"
        if fails:
            msg += f", {fails} übersprungen"
        self.status.config(text=msg + "  -  Doppelklick auf eine Zeile öffnet die Rechnungsansicht.")
        self._set_busy(False)

    def _update_stats(self):
        ok = sum(1 for r in self.results if r.ok and not r.skipped)
        fail = sum(1 for r in self.results if not r.ok)
        total = 0.0
        for r in self.results:
            if r.ok and not r.skipped and r.meta:
                try:
                    total += float(r.meta.total.replace(",", "."))
                except (ValueError, AttributeError):
                    pass
        self.stat_cards["ok"].config(text=str(ok))
        self.stat_cards["fail"].config(text=str(fail))
        self.stat_cards["sum"].config(text=f"{total:,.2f}".replace(",", "X").replace(".", ",").replace("X", "."))
        self.stat_cards["n"].config(text=str(len(self.results)))

    def _check_update_silent(self):
        """Hintergrund-Update-Prüfung beim Start (stumm, außer bei Treffer)."""
        def worker():
            info = check_for_update()
            if info is not None:
                self.after(0, lambda: self._update_found(info, quiet=True))

        threading.Thread(target=worker, daemon=True).start()

    def check_update_manual(self, on_done: Callable[[str], None] | None = None):
        """Manuelle Update-Prüfung (z. B. aus dem Über-Dialog)."""
        def worker():
            info = check_for_update()
            if info is not None:
                self.after(0, lambda: self._update_found(info, quiet=True))
                msg = (f"Neue Version {info.latest_version} verfügbar.\n"
                       "Die Downloadseite wird geöffnet.")
                self.after(0, lambda: self.open_update_page())
            else:
                msg = (f"Sie verwenden die aktuelle Version ({__version__}) "
                       "oder das Update konnte nicht geprüft werden.")
            if on_done is not None:
                self.after(0, lambda: on_done(msg))

        threading.Thread(target=worker, daemon=True).start()

    def _update_found(self, info: UpdateInfo, quiet: bool = False):
        """Zeigt einen gefundenen Update-Hinweis an."""
        self._update_info = info
        self._refresh_update_button()
        self.status.config(
            text=f"Neue Version {info.latest_version} verfügbar - "
                 "über den Button 'Update' herunterladen.")
        if not quiet:
            messagebox.showinfo(
                APP_NAME,
                f"Neue Version {info.latest_version} verfügbar "
                f"(installiert: {info.current_version}).\n\n"
                "Über den Button 'Update' gelangen Sie zur Downloadseite.",
            )

    def _refresh_update_button(self):
        """Aktualisiert den Update-Button nach einem Theme-/Layout-Neuaufbau."""
        btn = getattr(self, "btn_update", None)
        if btn is None:
            return
        if self._update_info is not None:
            btn.config(
                text=f"Update {self._update_info.latest_version}",
                state="normal",
            )
        else:
            btn.config(text="Update", state="disabled")

    def open_update_page(self):
        """Öffnet die Release-Seite im Standardbrowser."""
        url = self._update_info.download_url if self._update_info else RELEASES_PAGE_URL
        webbrowser.open(url)

    def clear_list(self):
        self.results.clear()
        self.table.refresh()
        self._update_stats()
        self.status.config(text="Liste geleert.")
        self.progress.config(value=0)

    def choose_archive(self):
        folder = filedialog.askdirectory(title="Archiv-Zielordner wählen",
                                         initialdir=str(self.archive_root))
        if folder:
            self.archive_root = Path(folder)
            self._save_settings()
            self.lbl_archive.config(text=f"Archiv: {self.archive_root}")

    def open_archive(self):
        self._open_path(self.archive_root)

    def show_overview(self):
        """Zeigt alle importierten E-Rechnungen aus der Archiv-Indexdatei."""
        try:
            rows = read_index(self.archive_root)
        except Exception as exc:
            messagebox.showerror(APP_NAME, f"Index konnte nicht gelesen werden:\n{exc}")
            return
        if not rows:
            messagebox.showinfo(
                APP_NAME,
                "Noch keine importierten E-Rechnungen im Archiv\n"
                f"({self.archive_root}).")
            return

        def open_row(row: dict, extern: bool = False):
            candidates = [
                Path(row["Archivdatei"]) if row.get("Archivdatei") else None,
                Path(row["Originaldatei"]) if row.get("Originaldatei") else None,
            ]
            xml_path = (Path(row["XML-Datei"])
                        if row.get("XML-Datei") else None)
            for path in candidates:
                if path and path.exists():
                    if extern:
                        self._open_path(path)
                    else:
                        self.open_viewer(path, xml_path)
                    return
            messagebox.showwarning(
                APP_NAME,
                "Die Datei wurde weder im Archiv noch am Originalort "
                "gefunden und wurde evtl. verschoben oder gelöscht.")

        ArchiveOverview(self, rows, open_row)

    def open_pdf(self, path: Path):
        """Öffnet die archivierte PDF in der integrierten Rechnungsansicht."""
        self.open_viewer(path)

    def open_viewer(self, pdf_path: Path | None, xml_path: Path | None = None):
        """Integrierte Rechnungsansicht (PDF + XML) ohne externes Programm."""
        pdf_path = Path(pdf_path) if pdf_path else None
        if pdf_path and pdf_path.exists():
            open_invoice_viewer(self, self.P, pdf_path, xml_path,
                                on_extern_open=self._open_path)
        else:
            messagebox.showwarning(
                APP_NAME,
                "Die Datei wurde nicht gefunden und wurde evtl. verschoben "
                "oder gelöscht.")

    @staticmethod
    def _open_path(path: Path):
        try:
            os.startfile(str(path))  # Windows
        except AttributeError:
            subprocess.Popen(["xdg-open", str(path)])
        except Exception as exc:
            messagebox.showerror(APP_NAME, f"Konnte '{path}' nicht öffnen:\n{exc}")


def run():
    app = DocuFeRDApp()
    app.mainloop()


if __name__ == "__main__":
    run()
