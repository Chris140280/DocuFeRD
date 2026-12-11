"""DocuFeRD - Integrierte Anzeige archivierter Rechnungen.

Enthält einen PDF-Viewer (Rendering über pypdfium2, ohne externes
Programm) und einen XML-Viewer (E-Rechnungs-XML mit Syntax-Hervorhebung
und Suche). Beide werden als Reiter eines gemeinsamen Fensters
("Rechnungsansicht") geöffnet.

Der PDF-Viewer arbeitet nur lesend auf der archivierten Datei; es werden
keine Änderungen an Archivdaten vorgenommen.

SPDX-License-Identifier: MIT
Copyright (c) 2025 CHFDev - Christian Franke
"""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk
from xml.etree import ElementTree as ET

try:  # PDF-Rendering; im Notfall (fehlendes Modul) fällt der Viewer zurück
    import pypdfium2 as pdfium
    from PIL import ImageTk

    PDFIUM_AVAILABLE = True
    PDFIUM_IMPORT_ERROR = ""
except Exception as _exc:  # pragma: no cover - nur bei fehlender Installation
    pdfium = None
    ImageTk = None
    PDFIUM_AVAILABLE = False
    PDFIUM_IMPORT_ERROR = str(_exc)

MAX_RENDER_CACHE = 12     # gerenderte Seitenbilder im Speicher behalten
DEFAULT_ZOOM = 1.5        # 100 % = 72 dpi (PDF-Punkt); Voreinstellung 150 %


def find_xml_for_pdf(pdf_path: Path) -> Path | None:
    """Liefert die neben der PDF liegende XML (gleiche Basisbezeichnung)."""
    pdf_path = Path(pdf_path)
    candidate = pdf_path.with_suffix(".xml")
    if candidate.exists():
        return candidate
    return None


class InvoiceViewer(tk.Toplevel):
    """Rechnungsansicht: Reiter für PDF (integrierter Viewer) und XML."""

    def __init__(self, master, palette: dict, pdf_path: Path,
                 xml_path: Path | None = None,
                 on_extern_open=None):
        P = palette
        super().__init__(master)
        self.P = P
        self.pdf_path = Path(pdf_path)
        self.xml_path = Path(xml_path) if xml_path else find_xml_for_pdf(pdf_path)
        self.on_extern_open = on_extern_open

        self.title(f"Rechnungsansicht - {self.pdf_path.name}")
        self.configure(bg=P["bg"])
        self.geometry("1080x820")
        self.minsize(640, 420)

        notebook = ttk.Notebook(self)
        style = ttk.Style(self)
        style.configure("Viewer.TNotebook", background=P["bg"], borderwidth=0)
        style.configure("Viewer.TNotebook.Tab", background=P["panel"],
                        foreground=P["fg_dim"], padding=(14, 8), borderwidth=0)
        style.map("Viewer.TNotebook.Tab",
                  background=[("selected", P["heading_active"])],
                  foreground=[("selected", P["fg"])])
        notebook.pack(fill="both", expand=True, padx=10, pady=(10, 4))

        self.pdf_tab = PdfViewerTab(notebook, P, self.pdf_path)
        self.xml_tab = XmlViewerTab(notebook, P, self.xml_path)
        notebook.add(self.pdf_tab, text="PDF")
        notebook.add(self.xml_tab, text="Rechnungs-XML")

        if self.pdf_tab.load_failed and self.xml_tab.load_failed:
            # Weder PDF noch XML darstellbar (z. B. pypdfium2 fehlt)
            notebook.destroy()
            msg = ("Die Rechnung konnte nicht im Fenster angezeigt werden.\n\n"
                   + self.pdf_tab.error_message
                   + ("\n\n" + self.xml_tab.error_message
                      if self.xml_path and self.xml_tab.error_message else ""))
            ttk.Label(self, text=msg, style="Sub.TLabel",
                      wraplength=460, justify="left").pack(padx=24, pady=16,
                                                           anchor="w")
        elif self.pdf_tab.load_failed:
            notebook.hide(self.pdf_tab)
        elif self.xml_tab.load_failed or self.xml_path is None:
            notebook.hide(self.xml_tab)

        bottom = ttk.Frame(self)
        bottom.pack(fill="x", padx=10, pady=(2, 10))
        ttk.Label(bottom,
                  text="Nur-Anzeige: Archivdateien werden nicht verändert.",
                  style="Sub.TLabel").pack(side="left")
        if self.on_extern_open is not None:
            ttk.Button(bottom, text="Extern öffnen", style="Ghost.TButton",
                       command=self._open_extern).pack(side="right")
        ttk.Button(bottom, text="Schließen", style="Primary.TButton",
                   command=self.destroy).pack(side="right", padx=(0, 8))

        self.bind("<Escape>", lambda _e: self.destroy())
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _open_extern(self):
        try:
            self.on_extern_open(self.pdf_path)
        finally:
            self._on_close()

    def _on_close(self):
        self.pdf_tab.close()
        self.destroy()


class PdfViewerTab(ttk.Frame):
    """PDF-Seitenansicht: Rendert Seiten mit pypdfium2 in ein Canvas."""

    def __init__(self, master, P: dict, pdf_path: Path):
        super().__init__(master)
        self.P = P
        self.pdf_path = Path(pdf_path)
        self.doc = None
        self.page_count = 0
        self.page_index = 0
        self.zoom = DEFAULT_ZOOM
        self.fit_width = False
        self._images: dict[tuple[int, float], ImageTk.PhotoImage] = {}
        self._image_ref = None
        self.load_failed = False
        self.error_message = ""

        if not PDFIUM_AVAILABLE:
            self.load_failed = True
            self.error_message = ("Das PDF-Rendermodul (pypdfium2) ist nicht "
                                  "installiert.\nBitte über 'Extern öffnen' "
                                  "anzeigen.")
            self._build_unavailable()
            return

        try:
            self.doc = pdfium.PdfDocument(str(self.pdf_path))
            self.page_count = len(self.doc)
        except Exception as exc:
            self.load_failed = True
            self.error_message = f"PDF konnte nicht gelesen werden:\n{exc}"
            self._build_unavailable()
            return

        self._build()

    # ------------------------------------------------------------------
    def _build_unavailable(self):
        ttk.Label(self, text=self.error_message, style="Sub.TLabel",
                  wraplength=420, justify="left").pack(padx=20, pady=20,
                                                       anchor="w")

    def _build(self):
        P = self.P
        # Werkzeugleiste
        bar = ttk.Frame(self)
        bar.pack(fill="x", padx=8, pady=(8, 4))
        self.btn_prev = ttk.Button(bar, text="\u25c0 Seite", width=9,
                                   style="Ghost.TButton",
                                   command=self.prev_page)
        self.btn_prev.pack(side="left")
        self.btn_next = ttk.Button(bar, text="Seite \u25b6", width=9,
                                   style="Ghost.TButton",
                                   command=self.next_page)
        self.btn_next.pack(side="left", padx=(4, 10))
        self.var_page = tk.StringVar()
        self.var_page.trace_add("write", lambda *_: self._on_page_entry())
        ttk.Entry(bar, textvariable=self.var_page, width=6,
                  justify="center").pack(side="left")
        self.lbl_pages = ttk.Label(bar, text="", style="Sub.TLabel")
        self.lbl_pages.pack(side="left", padx=(6, 0))

        ttk.Label(bar, text="Zoom:", style="Sub.TLabel").pack(
            side="left", padx=(18, 6))
        self.btn_zoom_out = ttk.Button(bar, text="\u2212", width=3,
                                       style="Ghost.TButton",
                                       command=self.zoom_out)
        self.btn_zoom_out.pack(side="left")
        self.lbl_zoom = ttk.Label(bar, text="", style="Sub.TLabel", width=6)
        self.lbl_zoom.pack(side="left", padx=4)
        self.btn_zoom_in = ttk.Button(bar, text="+", width=3,
                                      style="Ghost.TButton",
                                      command=self.zoom_in)
        self.btn_zoom_in.pack(side="left")
        ttk.Button(bar, text="Seitenbreite", style="Ghost.TButton",
                   command=self.fit_to_width).pack(side="left", padx=(8, 0))
        self.lbl_info = ttk.Label(bar, text=self.pdf_path.name,
                                  style="Sub.TLabel")
        self.lbl_info.pack(side="right")

        # Ansichtsfläche
        wrap = ttk.Frame(self, style="Panel.TFrame", padding=1)
        wrap.pack(fill="both", expand=True, padx=8, pady=(4, 8))
        self.canvas = tk.Canvas(wrap, bg=P["row"], highlightthickness=0)
        hsb = ttk.Scrollbar(wrap, orient="horizontal",
                            command=self.canvas.xview)
        vsb = ttk.Scrollbar(wrap, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(xscrollcommand=hsb.set, yscrollcommand=vsb.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        wrap.rowconfigure(0, weight=1)
        wrap.columnconfigure(0, weight=1)

        self.canvas.bind("<MouseWheel>", self._on_wheel)
        self.canvas.bind("<Shift-MouseWheel>", self._on_wheel_h)
        self.canvas.bind("<Configure>", lambda _e: self._on_resize())
        # Tasten nur im Viewer-Fenster (wird mit dem Fenster aufgehoben)
        top = self.winfo_toplevel()
        top.bind("<Control-plus>", lambda _e: self.zoom_in())
        top.bind("<Control-KP_Add>", lambda _e: self.zoom_in())
        top.bind("<Control-minus>", lambda _e: self.zoom_out())
        top.bind("<Control-KP_Subtract>", lambda _e: self.zoom_out())
        top.bind("<Prior>", lambda _e: self._key_nav(self.prev_page))
        top.bind("<Next>", lambda _e: self._key_nav(self.next_page))
        top.bind("<Left>", lambda _e: self._key_nav(self.prev_page))
        top.bind("<Right>", lambda _e: self._key_nav(self.next_page))

        self._update_nav()
        self.after(60, self._initial_fit)

    def _initial_fit(self):
        """Beim ersten Anzeigen auf Fensterbreite einpassen."""
        if self.page_count and self.winfo_width() > 40:
            self.fit_to_width()
        else:
            self.after(80, self._initial_fit)

    # ------------------------------------------------------------------
    def _render_page(self, index: int) -> ImageTk.PhotoImage | None:
        key = (index, self.zoom)
        img = self._images.get(key)
        if img is not None:
            return img
        try:
            page = self.doc[index]
            pil = page.render(scale=self.zoom).to_pil()
            img = ImageTk.PhotoImage(pil)
        except Exception as exc:
            messagebox.showerror(
                "Rechnungsansicht",
                f"Seite {index + 1} konnte nicht gerendert werden:\n{exc}")
            return None
        self._images[key] = img
        # Cache begrenzen (gerenderte Seiten belegen viel Speicher)
        if len(self._images) > MAX_RENDER_CACHE:
            for old in list(self._images)[:-MAX_RENDER_CACHE]:
                self._images.pop(old, None)
        return img

    def show_page(self, index: int):
        if not self.doc:
            return
        index = max(0, min(index, self.page_count - 1))
        img = self._render_page(index)
        if img is None:
            return
        self.page_index = index
        canvas = self.canvas
        canvas.delete("all")
        self._image_ref = img
        w, h = img.width(), img.height()
        pad = 12
        canvas.create_image(pad, pad, image=img, anchor="nw")
        canvas.configure(scrollregion=(0, 0, w + 2 * pad, h + 2 * pad))
        canvas.yview_moveto(0)
        canvas.xview_moveto(0)
        self._update_nav()

    def _update_nav(self):
        self.var_page.set(str(self.page_index + 1))
        self.lbl_pages.config(text=f"von {self.page_count}")
        self.lbl_zoom.config(text=f"{int(self.zoom * 100)} %")
        state_prev = "!disabled" if self.page_index > 0 else "disabled"
        state_next = ("!disabled" if self.page_index < self.page_count - 1
                      else "disabled")
        self.btn_prev.state([state_prev])
        self.btn_next.state([state_next])

    def _on_page_entry(self):
        text = self.var_page.get().strip()
        if not text.isdigit():
            return
        page = int(text)
        if 1 <= page <= self.page_count and page - 1 != self.page_index:
            self.show_page(page - 1)

    def next_page(self):
        if self.page_index < self.page_count - 1:
            self.show_page(self.page_index + 1)

    def prev_page(self):
        if self.page_index > 0:
            self.show_page(self.page_index - 1)

    def zoom_in(self):
        self.zoom = min(self.zoom * 1.25, 8.0)
        self.show_page(self.page_index)

    def zoom_out(self):
        self.zoom = max(self.zoom / 1.25, 0.2)
        self.show_page(self.page_index)

    def fit_to_width(self):
        """Skaliert die aktuelle Seite auf die Canvas-Breite."""
        if not self.doc:
            return
        try:
            page = self.doc[self.page_index]
            w_pt, _h_pt = page.get_size()
        except Exception:
            return
        canvas_w = self.canvas.winfo_width() - 2 * 12
        if canvas_w > 40 and w_pt > 0:
            self.zoom = max(0.2, min(canvas_w / w_pt, 8.0))
            self.show_page(self.page_index)

    def _on_resize(self):
        # Nach Fenstergrößenänderung einmalig neu einpassen (debounced)
        if getattr(self, "_fit_pending", False):
            return
        self._fit_pending = True
        self.after(400, self._resize_done)

    def _resize_done(self):
        self._fit_pending = False
        self.fit_to_width()

    def _key_nav(self, action):
        """Blättert nur, wenn der Fokus nicht in einem Eingabefeld liegt."""
        try:
            focus = self.winfo_toplevel().focus_get()
        except Exception:
            focus = None
        if isinstance(focus, (tk.Entry, tk.Text)):
            return
        action()

    def _on_wheel(self, event):
        self.canvas.yview_scroll(-1 * (event.delta // 120), "units")

    def _on_wheel_h(self, event):
        self.canvas.xview_scroll(-1 * (event.delta // 120), "units")

    def close(self):
        """Gibt das PDF-Dokument und gerenderte Bilder frei."""
        try:
            if self.doc is not None:
                self.doc.close()
        except Exception:
            pass
        self.doc = None
        self._images.clear()
        self._image_ref = None


class XmlViewerTab(ttk.Frame):
    """XML-Ansicht: formatierte E-Rechnungs-XML mit Hervorhebung und Suche."""

    MONO_FONT = ("Consolas", 10)

    def __init__(self, master, P: dict, xml_path: Path | None):
        super().__init__(master)
        self.P = P
        self.xml_path = xml_path
        self.load_failed = False
        self.error_message = ""
        self._search_from = "1.0"

        if xml_path is None or not Path(xml_path).exists():
            self.load_failed = True
            self.error_message = ("Keine Rechnungs-XML gefunden (wird beim "
                                  "Import als .xml neben der PDF abgelegt, "
                                  "sofern 'XML mit speichern' aktiv war).")
            ttk.Label(self, text=self.error_message, style="Sub.TLabel",
                      wraplength=420, justify="left").pack(padx=20, pady=20,
                                                           anchor="w")
            return

        try:
            raw = Path(xml_path).read_bytes()
            text = self._pretty_text(raw)
        except Exception as exc:
            self.load_failed = True
            self.error_message = f"XML konnte nicht gelesen werden:\n{exc}"
            ttk.Label(self, text=self.error_message, style="Sub.TLabel",
                      wraplength=420, justify="left").pack(padx=20, pady=20,
                                                           anchor="w")
            return

        self._build(text)

    # ------------------------------------------------------------------
    @staticmethod
    def _pretty_text(raw: bytes) -> str:
        """Formatiert die XML lesbar (Elemente mit Kindern mehrzeilig)."""
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("latin-1", errors="replace")
        try:
            root = ET.fromstring(text)
        except ET.ParseError:
            return text  # nicht wohlgeformt: Rohtext anzeigen
        _indent(root)
        return ET.tostring(root, encoding="unicode")

    def _build(self, text: str):
        P = self.P
        bar = ttk.Frame(self)
        bar.pack(fill="x", padx=8, pady=(8, 4))
        ttk.Label(bar, text="Suchen:", style="Sub.TLabel").pack(side="left")
        self.var_search = tk.StringVar()
        entry = ttk.Entry(bar, textvariable=self.var_search, width=32)
        entry.pack(side="left", padx=(8, 4))
        entry.bind("<Return>", lambda _e: self.find_next())
        ttk.Button(bar, text="Weitersuchen", style="Ghost.TButton",
                   command=self.find_next).pack(side="left")
        ttk.Label(bar, text=str(self.xml_path), style="Sub.TLabel").pack(
            side="right")

        wrap = ttk.Frame(self, style="Panel.TFrame", padding=1)
        wrap.pack(fill="both", expand=True, padx=8, pady=(4, 8))
        self.text = tk.Text(wrap, wrap="none", font=self.MONO_FONT,
                            bg=P["row"], fg=P["fg"], insertbackground=P["fg"],
                            relief="flat", padx=10, pady=8,
                            selectbackground=P["accent"],
                            selectforeground=P["selection_fg"])
        vsb = ttk.Scrollbar(wrap, orient="vertical", command=self.text.yview)
        hsb = ttk.Scrollbar(wrap, orient="horizontal", command=self.text.xview)
        self.text.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.text.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        wrap.rowconfigure(0, weight=1)
        wrap.columnconfigure(0, weight=1)

        self.text.tag_configure("markup", foreground=P["accent"])
        self.text.tag_configure("attrval", foreground=P["warn"])
        self.text.tag_configure("comment", foreground=P["fg_dim"])
        self.text.tag_configure("found", background=P["accent"],
                                foreground=P["selection_fg"])

        self.text.insert("1.0", text)
        self._highlight()
        self.text.configure(state="disabled")
        self.text.bind("<Control-f>", self._focus_search)

    def _focus_search(self, _event=None):
        """Fokussiert das Suchfeld der Werkzeugleiste."""
        for child in self.winfo_children():
            if isinstance(child, ttk.Frame):
                for sub in child.winfo_children():
                    if isinstance(sub, ttk.Entry):
                        sub.focus_set()
                        return

    # ------------------------------------------------------------------
    @staticmethod
    def _highlight_spans(text: str):
        """Erzeugt (Start, Ende, Tagname)-Spannen für die Hervorhebung."""
        import re
        spans = []
        # Kommentare und Verarbeitungsanweisungen
        for m in re.finditer(r"<!--.*?-->", text, re.DOTALL):
            spans.append((m.start(), m.end(), "comment"))
        for m in re.finditer(r"<\?.*?\?>", text, re.DOTALL):
            spans.append((m.start(), m.end(), "comment"))
        # Elemente: Markup in Blau, Attributwerte orange
        for m in re.finditer(r"<[^<>!?/][^<>]*>", text):
            spans.append((m.start(), m.end(), "markup"))
            head = m.group(0)
            for am in re.finditer(r'"[^"]*"|\'[^\']*\'', head):
                s = m.start() + am.start()
                spans.append((s, s + len(am.group(0)), "attrval"))
        return spans

    def _highlight(self):
        text_widget = self.text
        content = text_widget.get("1.0", "end-1c")
        # Zeilenindex-Suche: Zeichenoffset -> "Zeile.Spalte"
        line_starts = [0]
        for i, ch in enumerate(content):
            if ch == "\n":
                line_starts.append(i + 1)
        import bisect

        def pos(offset: int) -> str:
            line = bisect.bisect_right(line_starts, offset) - 1
            return f"{line + 1}.{offset - line_starts[line]}"

        for start, end, tag in self._highlight_spans(content):
            # Duplikate durch kommentar/markup-Überlappung vermeiden:
            # spätere (spezifischere) Spannen gelten, da Attributwerte
            # innerhalb des Markup-Bereichs liegen.
            text_widget.tag_add(tag, pos(start), pos(end))

    # ------------------------------------------------------------------
    def find_next(self):
        """Sucht das nächste Vorkommen des Suchbegriffs ( Enter = weiter)."""
        term = self.var_search.get().strip()
        self.text.tag_remove("found", "1.0", "end")
        if not term:
            return
        start = self.text.search(term, self._search_from,
                                 nocase=True, stopindex="end")
        if not start:
            self._search_from = "1.0"
            start = self.text.search(term, "1.0", nocase=True, stopindex="end")
            if not start:
                return
        end = f"{start}+{len(term)}c"
        self.text.tag_add("found", start, end)
        self.text.see(start)
        line = int(start.split(".")[0])
        self.text.yview_moveto(max(0.0, (line - 5) / max(
            1, int(self.text.index("end-1c").split(".")[0]))))
        self._search_from = end


def _indent(elem, level: int = 0):
    """ElementTree-Rezept: rückt Elemente ein, lässt Textknoten inline."""
    pad = "\n" + "  " * level
    if len(elem):
        if not (elem.text or "").strip():
            elem.text = pad + "  "
        for child in elem:
            _indent(child, level + 1)
            if not (child.tail or "").strip():
                child.tail = pad + "  "
        if not (elem[-1].tail or "").strip():
            elem[-1].tail = pad
    elif level and not (elem.tail or "").strip():
        elem.tail = pad


def open_invoice_viewer(master, palette: dict, pdf_path: Path,
                        xml_path: Path | None = None, on_extern_open=None
                        ) -> InvoiceViewer:
    """Öffnet die integrierte Rechnungsansicht (PDF- und XML-Reiter)."""
    return InvoiceViewer(master, palette, pdf_path, xml_path,
                         on_extern_open=on_extern_open)
