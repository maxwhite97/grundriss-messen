# -*- coding: utf-8 -*-
"""
Grundriss-Messen
================
Grundriss (PDF, JPG, PNG, BMP, TIFF) laden, Maßstab festlegen, Strecken und Flächen messen.

Bedienung
---------
Maßstab:   "Maßstab 1:…" (z. B. 1:100) ODER "Kalibrieren": zwei Punkte auf eine
           bekannte Strecke klicken und deren reale Länge eingeben (genauer!).
Strecke:   Klicken = Punkt setzen · Doppelklick / Enter / Rechtsklick = fertig
Fläche:    Klicken = Eckpunkt · Klick auf ersten Punkt / Doppelklick / Enter = fertig
Shift:     waagerecht/senkrecht einrasten
Mausrad:   zoomen · Mittlere Maustaste (oder "Verschieben") = Ansicht schieben
Esc:       abbrechen · Backspace: letzten Punkt zurück · Entf: Messung löschen
"""
import csv
import json
import math
import os
import re
import sys
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, simpledialog, ttk

try:
    import pymupdf as fitz
except ImportError:  # ältere PyMuPDF-Versionen
    import fitz
from PIL import Image, ImageTk

MM_PER_PT = 25.4 / 72.0  # 1 PDF-Punkt in Millimetern (Papiermaß)

COL = {"dist": "#e11d48", "area": "#2563eb", "calib": "#d97706", "sel": "#f59e0b",
       "snap": "#16a34a"}

SWATCHES = ["#e11d48", "#f97316", "#eab308", "#16a34a", "#06b6d4",
            "#2563eb", "#9333ea", "#111827"]

HINTS = {
    "hand": "Verschieben: ziehen = Ansicht schieben · Knotenpunkt ziehen = Punkt verschieben "
            "(Shift = waagerecht/senkrecht) · Klick auf Messung = auswählen",
    "dist": "Strecke: Klick = Punkt · Doppelklick/Enter/Rechtsklick = fertig · "
            "Backspace = Punkt zurück · Esc = abbrechen · Shift = waagerecht/senkrecht",
    "area": "Fläche: Klick = Eckpunkt · ersten Punkt anklicken/Doppelklick/Enter = fertig · "
            "Backspace = Punkt zurück · Esc = abbrechen · Shift = waagerecht/senkrecht",
    "calib": "Kalibrieren: zwei Endpunkte einer Strecke mit bekannter Länge anklicken",
}


def fmt(v, n=2):
    """Zahl im deutschen Format (1.234,56)."""
    s = f"{v:,.{n}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def num(v):
    return f"{v:.3f}".replace(".", ",")


def parse_length(text):
    """'5,25' -> 5.25 m, '520 cm', '5.250 mm' -> Meter. None bei Fehler."""
    m = re.match(r"^\s*([0-9]+(?:\.[0-9]+)*(?:,[0-9]+)?)\s*(mm|cm|m)?\s*$", text.lower())
    if not m:
        return None
    s, unit = m.groups()
    if "." in s:
        grouped = re.match(r"^[1-9][0-9]{0,2}(\.[0-9]{3})+(,[0-9]+)?$", s)
        # Punkt = Tausenderpunkt bei mm/cm, mit Komma dahinter oder mehrfach.
        # "5.250" bzw. "5.250 m" bleibt dagegen 5,25 m.
        if grouped and (unit in ("mm", "cm") or "," in s or s.count(".") > 1):
            s = s.replace(".", "")
        elif "," in s or s.count(".") > 1:
            return None
    v = float(s.replace(",", "."))
    return v * {"mm": 0.001, "cm": 0.01, "m": 1.0, None: 1.0}[unit]


def is_crossed(pts):
    """True, wenn sich zwei Kanten des geschlossenen Vielecks kreuzen."""
    def side(a, b, p):
        return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])

    n = len(pts)
    edges = [(pts[i], pts[(i + 1) % n]) for i in range(n)]
    for i in range(n):
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:   # benachbarte Kanten
                continue
            (a, b), (c, d) = edges[i], edges[j]
            if side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0:
                return True
    return False


class App:
    def __init__(self, root):
        self.root = root
        root.title("Grundriss-Messen")
        root.geometry("1300x820")

        self.doc = None
        self.path = None
        self.page_no = 0
        self.zoom = 1.0
        self.ox = 0.0
        self.oy = 0.0
        self.m_per_pt = None      # reale Meter pro PDF-Punkt
        self.scale_src = ""
        self.meas = []            # {"type","page","pts":[(x,y) in PDF-Punkten]}
        self.cur = []
        self.sel = None
        self.pan = None
        self.press = None
        self.last_click = None    # Bildschirmposition des letzten Klicks
        self.vdrag = None
        self.proj_path = None
        self.saved_state = None
        self.is_image = False
        self.img_px = None
        self.photo = None
        self.render_job = None
        self.mode = tk.StringVar(value="hand")

        self.build_ui()
        self.on_mode()
        root.protocol("WM_DELETE_WINDOW", self.on_close)

    # ------------------------------------------------------------------ UI
    def build_ui(self):
        r = self.root
        tb = ttk.Frame(r, padding=4)
        tb.pack(side="top", fill="x")
        ttk.Button(tb, text="Plan öffnen…", command=self.open_pdf).pack(side="left")
        ttk.Button(tb, text="Projekt öffnen…", command=self.open_project).pack(side="left", padx=(4, 0))
        ttk.Button(tb, text="Speichern", command=self.save_project).pack(side="left", padx=(4, 0))
        mb = tk.Menu(r)
        fm = tk.Menu(mb, tearoff=0)
        fm.add_command(label="Plan öffnen…", accelerator="Strg+O", command=self.open_pdf)
        fm.add_separator()
        fm.add_command(label="Projekt öffnen…", accelerator="Strg+Umschalt+O",
                       command=self.open_project)
        fm.add_command(label="Projekt speichern", accelerator="Strg+S",
                       command=self.save_project)
        fm.add_command(label="Projekt speichern unter…", accelerator="Strg+Umschalt+S",
                       command=lambda: self.save_project(True))
        fm.add_separator()
        fm.add_command(label="Messungen als CSV exportieren…", command=self.export_csv)
        fm.add_separator()
        fm.add_command(label="Beenden", command=self.on_close)
        mb.add_cascade(label="Datei", menu=fm)
        r.config(menu=mb)
        ttk.Separator(tb, orient="vertical").pack(side="left", fill="y", padx=6)
        ttk.Button(tb, text="◀", width=3,
                   command=lambda: self.goto_page(self.page_no - 1)).pack(side="left")
        self.page_lbl = ttk.Label(tb, text="Seite –", width=11, anchor="center")
        self.page_lbl.pack(side="left")
        ttk.Button(tb, text="▶", width=3,
                   command=lambda: self.goto_page(self.page_no + 1)).pack(side="left")
        ttk.Button(tb, text="Einpassen", command=self.fit).pack(side="left", padx=(6, 0))
        ttk.Separator(tb, orient="vertical").pack(side="left", fill="y", padx=6)
        for text, val in [("Verschieben", "hand"), ("Strecke", "dist"),
                          ("Fläche", "area"), ("Kalibrieren", "calib")]:
            ttk.Radiobutton(tb, text=text, value=val, variable=self.mode,
                            style="Toolbutton", command=self.on_mode).pack(side="left", padx=1)
        ttk.Separator(tb, orient="vertical").pack(side="left", fill="y", padx=6)
        ttk.Button(tb, text="Maßstab 1:… eingeben", command=self.set_ratio).pack(side="left")

        # Statusleiste
        sb = ttk.Frame(r, padding=(6, 2))
        sb.pack(side="bottom", fill="x")
        self.status = ttk.Label(sb, text="")
        self.status.pack(side="left")
        self.info_lbl = ttk.Label(sb, text="")
        self.info_lbl.pack(side="right")

        main = ttk.Frame(r)
        main.pack(fill="both", expand=True)

        side = ttk.Frame(main, width=330, padding=6)
        side.pack(side="right", fill="y")
        side.pack_propagate(False)
        self.scale_lbl = ttk.Label(side, text="Maßstab: nicht gesetzt", foreground="#b91c1c",
                                   font=("Segoe UI", 10, "bold"), wraplength=310)
        self.scale_lbl.pack(anchor="w", pady=(0, 8))
        ttk.Label(side, text="Messungen", font=("Segoe UI", 11, "bold")).pack(anchor="w")
        tf = ttk.Frame(side)
        tf.pack(fill="both", expand=True, pady=4)
        self.tree = ttk.Treeview(tf, columns=("typ", "wert", "s"), show="headings",
                                 selectmode="browse")
        self.tree.heading("typ", text="Nr / Typ")
        self.tree.heading("wert", text="Messwert")
        self.tree.heading("s", text="Seite")
        self.tree.column("typ", width=80, stretch=False)
        self.tree.column("wert", width=170)
        self.tree.column("s", width=45, stretch=False, anchor="center")
        sc = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sc.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sc.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self.on_tree_select)
        self.tree.bind("<Double-1>", self.on_tree_double)

        self.sum_lbl = ttk.Label(side, text="", justify="left")
        self.sum_lbl.pack(anchor="w", pady=4)
        ttk.Label(side, text="Messung auswählen (Liste oder im Plan anklicken), "
                             "dann Farbe wählen:", wraplength=300,
                  foreground="#555").pack(anchor="w", pady=(6, 0))
        cf = ttk.Frame(side)
        cf.pack(fill="x", pady=(2, 6))
        for hc in SWATCHES:
            tk.Button(cf, bg=hc, activebackground=hc, width=2, relief="flat",
                      command=lambda h=hc: self.set_color(h)).pack(side="left", padx=1)
        ttk.Button(cf, text="…", width=3, command=self.change_color).pack(side="left", padx=(4, 0))
        ttk.Button(cf, text="Std", width=4,
                   command=lambda: self.set_color(None)).pack(side="left", padx=1)
        ttk.Button(side, text="Ausgewählte löschen", command=self.delete_sel).pack(fill="x", pady=1)
        ttk.Button(side, text="Alle löschen", command=self.delete_all).pack(fill="x", pady=1)
        ttk.Button(side, text="Als CSV exportieren…", command=self.export_csv).pack(fill="x", pady=1)

        self.canvas = tk.Canvas(main, bg="#5b6270", highlightthickness=0)
        self.canvas.pack(side="left", fill="both", expand=True)
        c = self.canvas
        c.bind("<Button-1>", self.on_click)
        c.bind("<Double-Button-1>", self.on_double)
        c.bind("<B1-Motion>", self.on_drag)
        c.bind("<ButtonRelease-1>", self.on_release)
        c.bind("<Button-3>", lambda e: self.finish())
        c.bind("<ButtonPress-2>", lambda e: setattr(self, "pan", (e.x, e.y)))
        c.bind("<B2-Motion>", self.on_drag)
        c.bind("<ButtonRelease-2>", self.on_release)
        c.bind("<Motion>", self.on_motion)
        c.bind("<MouseWheel>", self.on_wheel)
        c.bind("<Button-4>", self.on_wheel)
        c.bind("<Button-5>", self.on_wheel)
        c.bind("<Configure>", lambda e: self.schedule_render(60))

        r.bind("<Return>", lambda e: self.finish())
        r.bind("<Escape>", lambda e: self.cancel())
        r.bind("<BackSpace>", lambda e: self.undo_point())
        r.bind("<Delete>", lambda e: self.delete_sel())
        r.bind("<Control-o>", lambda e: self.open_pdf())
        r.bind("<Control-O>", lambda e: self.open_project())
        r.bind("<Control-s>", lambda e: self.save_project())
        r.bind("<Control-S>", lambda e: self.save_project(True))
        r.bind("<Prior>", lambda e: self.goto_page(self.page_no - 1))
        r.bind("<Next>", lambda e: self.goto_page(self.page_no + 1))
        r.bind("<Key-f>", lambda e: self.fit())

    # ------------------------------------------------------- Koordinaten
    def to_screen(self, p):
        return p[0] * self.zoom + self.ox, p[1] * self.zoom + self.oy

    def to_pdf(self, sx, sy):
        return (sx - self.ox) / self.zoom, (sy - self.oy) / self.zoom

    # ------------------------------------------------------- Dokument
    def open_pdf(self, path=None):
        if path is None:
            path = filedialog.askopenfilename(
                title="Grundriss öffnen (PDF oder Bild)",
                filetypes=[("Pläne (PDF, JPG, PNG, …)",
                            "*.pdf *.jpg *.jpeg *.png *.bmp *.tif *.tiff"),
                           ("PDF-Dateien", "*.pdf"),
                           ("Bilder", "*.jpg *.jpeg *.png *.bmp *.tif *.tiff"),
                           ("Alle Dateien", "*.*")])
        if not path:
            return
        if not self.confirm_discard():
            return
        self.load_doc(path)

    def load_doc(self, path):
        """Lädt die Plandatei (PDF/Bild) und setzt Messungen und Maßstab zurück."""
        try:
            doc = fitz.open(path)
            if doc.needs_pass:
                pw = simpledialog.askstring("Passwort", "Das PDF ist passwortgeschützt:",
                                            show="*", parent=self.root)
                if not pw or not doc.authenticate(pw):
                    messagebox.showerror("Fehler", "Passwort falsch.")
                    return False
            if doc.page_count == 0:
                raise ValueError("Das PDF enthält keine Seiten.")
        except Exception as ex:
            messagebox.showerror("Fehler beim Öffnen", str(ex))
            return False
        self.doc, self.path = doc, path
        self.is_image = not doc.is_pdf
        self.img_px = None
        if self.is_image:
            try:
                with Image.open(path) as im:
                    self.img_px = im.size
            except Exception:
                pass
        self.page_no = 0
        self.meas, self.cur, self.sel = [], [], None
        self.m_per_pt = None
        self.update_scale_label()
        self.refresh_list()
        self.proj_path = None
        self.saved_state = self.state_json()
        self.update_title()
        self.fit()
        self.update_page_label()
        if self.is_image:
            self.set_status("Bild geladen. Maßstab bitte über „Kalibrieren“ festlegen "
                            "(Strecke mit bekannter Länge im Bild anklicken).")
        else:
            self.set_status("PDF geladen. Bitte zuerst den Maßstab festlegen "
                            "(1:… eingeben oder kalibrieren).")
        return True

    # ------------------------------------------------------- Projekt
    def state_json(self):
        return json.dumps({"scale": self.m_per_pt, "src": self.scale_src,
                           "meas": self.meas}, sort_keys=True)

    def update_title(self):
        if not self.doc:
            self.root.title("Grundriss-Messen")
        elif self.proj_path:
            self.root.title(f"Grundriss-Messen – {os.path.basename(self.proj_path)}"
                            f"  (Plan: {os.path.basename(self.path)})")
        else:
            self.root.title(f"Grundriss-Messen – {os.path.basename(self.path)}")

    def confirm_discard(self):
        """True, wenn weitergemacht werden darf (nichts Ungespeichertes / bewusst verworfen)."""
        if (not self.doc or not (self.meas or self.m_per_pt)
                or self.state_json() == self.saved_state):
            return True
        r = messagebox.askyesnocancel(
            "Ungespeicherte Änderungen",
            "Es gibt ungespeicherte Messungen/Einstellungen.\n\nAls Projekt speichern?")
        if r is None:
            return False
        if r:
            return self.save_project()
        return True

    def on_close(self):
        if self.confirm_discard():
            self.root.destroy()

    def save_project(self, as_new=False):
        if not self.doc:
            messagebox.showinfo("Projekt speichern", "Bitte zuerst einen Plan öffnen.")
            return False
        path = self.proj_path
        if as_new or not path:
            base = os.path.splitext(os.path.basename(self.path))[0]
            path = filedialog.asksaveasfilename(
                title="Projekt speichern", defaultextension=".gmp",
                initialfile=base + ".gmp", initialdir=os.path.dirname(self.path),
                filetypes=[("Grundriss-Messprojekt", "*.gmp"), ("Alle Dateien", "*.*")])
            if not path:
                return False
        rel = None
        try:
            rel = os.path.relpath(self.path, os.path.dirname(os.path.abspath(path)))
        except ValueError:   # anderes Laufwerk
            pass
        try:
            size = os.path.getsize(self.path)
        except OSError:      # Plan verschoben, gelöscht oder Laufwerk getrennt
            size = None
        data = {
            "format": "grundriss-messen", "version": 1,
            "plan": {"name": os.path.basename(self.path),
                     "path_abs": os.path.abspath(self.path), "path_rel": rel,
                     "size": size,
                     "pages": self.doc.page_count},
            "scale": {"m_per_pt": self.m_per_pt, "source": self.scale_src},
            "page": self.page_no,
            "measurements": [
                dict({"type": m["type"], "page": m["page"],
                      "pts": [[x, y] for x, y in m["pts"]]},
                     **({"color": m["color"]} if m.get("color") else {}))
                for m in self.meas],
        }
        try:
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
            os.replace(path + ".tmp", path)
        except Exception as ex:
            messagebox.showerror("Speichern fehlgeschlagen", str(ex))
            return False
        self.proj_path = path
        self.saved_state = self.state_json()
        self.update_title()
        self.set_status(f"Projekt gespeichert: {path}")
        if size is None:
            messagebox.showwarning(
                "Plan nicht erreichbar",
                "Das Projekt wurde gespeichert, aber die Plandatei ist nicht mehr "
                f"erreichbar:\n{self.path}\n\n"
                "Beim nächsten Öffnen musst du sie eventuell neu auswählen.")
        return True

    def open_project(self, path=None):
        if path is None:
            path = filedialog.askopenfilename(
                title="Projekt öffnen",
                filetypes=[("Grundriss-Messprojekt", "*.gmp"), ("Alle Dateien", "*.*")])
        if not path:
            return
        if not self.confirm_discard():
            return
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            if data.get("format") != "grundriss-messen":
                raise ValueError("Das ist keine gültige Projektdatei.")
            meas = []
            for m in data.get("measurements", []):
                pts = [(float(x), float(y)) for x, y in m["pts"]]
                if m["type"] not in ("dist", "area") or len(pts) < (2 if m["type"] == "dist" else 3):
                    raise ValueError("Ungültige Messung in der Projektdatei.")
                item = {"type": m["type"], "page": int(m["page"]), "pts": pts}
                if m.get("color"):
                    item["color"] = str(m["color"])
                meas.append(item)
            sc = data.get("scale", {})
            mpp = sc.get("m_per_pt")
            mpp = float(mpp) if mpp else None
            if mpp is not None and mpp <= 0:
                raise ValueError("Ungültiger Maßstab.")
            plan = data.get("plan", {})
        except Exception as ex:
            messagebox.showerror("Projekt konnte nicht gelesen werden", str(ex))
            return

        # Plandatei suchen: relativ zum Projekt, absoluter Pfad, gleicher Ordner
        pdir = os.path.dirname(os.path.abspath(path))
        cand = []
        if plan.get("path_rel"):
            cand.append(os.path.normpath(os.path.join(pdir, plan["path_rel"])))
        if plan.get("path_abs"):
            cand.append(plan["path_abs"])
        if plan.get("name"):
            cand.append(os.path.join(pdir, plan["name"]))
        plan_path = next((c for c in cand if os.path.isfile(c)), None)
        if not plan_path:
            messagebox.showinfo(
                "Plan nicht gefunden",
                f"Die Plandatei „{plan.get('name', '?')}“ wurde nicht gefunden.\n"
                "Bitte wähle sie manuell aus.")
            plan_path = filedialog.askopenfilename(
                title="Plandatei auswählen",
                filetypes=[("Pläne (PDF, JPG, PNG, …)",
                            "*.pdf *.jpg *.jpeg *.png *.bmp *.tif *.tiff"),
                           ("Alle Dateien", "*.*")])
            if not plan_path:
                return
        if not self.load_doc(plan_path):
            return
        pc = self.doc.page_count
        if (plan.get("pages") and plan["pages"] != pc) or \
                (plan.get("size") and plan["size"] != os.path.getsize(plan_path)):
            messagebox.showwarning(
                "Plan geändert?",
                "Die Plandatei weicht von der beim Speichern verwendeten ab "
                "(Dateigröße/Seitenzahl). Die Messpunkte könnten verschoben sein – "
                "bitte prüfen.")
        valid = [m for m in meas if 0 <= m["page"] < pc]
        if len(valid) != len(meas):
            messagebox.showwarning("Hinweis", f"{len(meas) - len(valid)} Messung(en) "
                                              "auf nicht vorhandenen Seiten wurden übersprungen.")
        self.meas = valid
        self.m_per_pt = mpp
        self.scale_src = sc.get("source") or "geladen"
        self.sel = None
        self.page_no = min(max(int(data.get("page", 0)), 0), pc - 1)
        self.update_scale_label()
        self.refresh_list()
        self.fit()
        self.update_page_label()
        self.proj_path = path
        self.saved_state = self.state_json()
        self.update_title()
        self.set_status(f"Projekt geladen: {os.path.basename(path)}")

    def goto_page(self, n):
        if not self.doc or n < 0 or n >= self.doc.page_count:
            return
        self.page_no = n
        self.cur = []
        # Auswahl gilt nur für die sichtbare Seite (sonst löscht Entf Unsichtbares)
        if self.sel is not None and self.meas[self.sel]["page"] != n:
            self.sel = None
            self.tree.selection_set(())
        self.fit()
        self.update_page_label()

    def update_page_label(self):
        if self.doc:
            self.page_lbl.config(text=f"Seite {self.page_no + 1} / {self.doc.page_count}")
            r = self.doc[self.page_no].rect
            if self.is_image and self.img_px:
                self.info_lbl.config(
                    text=f"Bild: {self.img_px[0]} × {self.img_px[1]} px")
            elif self.is_image:
                self.info_lbl.config(text="Bild")
            else:
                self.info_lbl.config(
                    text=f"PDF-Seitengröße: {fmt(r.width * MM_PER_PT, 0)} × "
                         f"{fmt(r.height * MM_PER_PT, 0)} mm")
        else:
            self.page_lbl.config(text="Seite –")
            self.info_lbl.config(text="")

    # ------------------------------------------------------- Ansicht
    def fit(self):
        if not self.doc:
            return
        self.canvas.update_idletasks()
        w = max(self.canvas.winfo_width(), 100)
        h = max(self.canvas.winfo_height(), 100)
        r = self.doc[self.page_no].rect
        self.zoom = min(w / r.width, h / r.height) * 0.96
        self.ox = (w - r.width * self.zoom) / 2
        self.oy = (h - r.height * self.zoom) / 2
        self.render()

    def schedule_render(self, ms=30):
        if self.render_job:
            self.root.after_cancel(self.render_job)
        self.render_job = self.root.after(ms, self.render)

    def render(self):
        self.render_job = None
        c = self.canvas
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        if not self.doc:
            c.create_text(w / 2, h / 2, fill="#e5e7eb", font=("Segoe UI", 14),
                          text="Grundriss (PDF, JPG oder PNG) über „Plan öffnen…“ laden\n"
                               "(oder Datei auf die .exe ziehen)", justify="center")
            return
        page = self.doc[self.page_no]
        pr = page.rect
        # Seitenrahmen / Schatten
        x0, y0 = self.to_screen((pr.x0, pr.y0))
        x1, y1 = self.to_screen((pr.x1, pr.y1))
        c.create_rectangle(x0 + 4, y0 + 4, x1 + 4, y1 + 4, fill="#3f4551", outline="")
        c.create_rectangle(x0, y0, x1, y1, fill="white", outline="")
        # nur den sichtbaren Ausschnitt rendern (auch bei großen Plänen schnell)
        vx0, vy0 = self.to_pdf(0, 0)
        vx1, vy1 = self.to_pdf(w, h)
        clip = fitz.Rect(vx0, vy0, vx1, vy1) & pr
        if not clip.is_empty and clip.width > 0 and clip.height > 0:
            try:
                pix = page.get_pixmap(matrix=fitz.Matrix(self.zoom, self.zoom),
                                      clip=clip, alpha=False)
                img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                self.photo = ImageTk.PhotoImage(img)
                c.create_image(pix.x + self.ox, pix.y + self.oy,
                               image=self.photo, anchor="nw")
            except Exception as ex:
                self.set_status(f"Renderfehler: {ex}")
        self.redraw_overlay()

    # ------------------------------------------------------- Berechnung
    def seg(self, a, b):
        return math.hypot(a[0] - b[0], a[1] - b[1]) * self.m_per_pt

    def path_len(self, pts, closed=False):
        s = sum(self.seg(a, b) for a, b in zip(pts, pts[1:]))
        if closed and len(pts) > 2:
            s += self.seg(pts[-1], pts[0])
        return s

    def poly_area(self, pts):
        s = 0.0
        n = len(pts)
        for i in range(n):
            x1, y1 = pts[i]
            x2, y2 = pts[(i + 1) % n]
            s += x1 * y2 - x2 * y1
        return abs(s) / 2 * self.m_per_pt ** 2

    @staticmethod
    def centroid(pts):
        a = cx = cy = 0.0
        n = len(pts)
        for i in range(n):
            x1, y1 = pts[i]
            x2, y2 = pts[(i + 1) % n]
            cr = x1 * y2 - x2 * y1
            a += cr
            cx += (x1 + x2) * cr
            cy += (y1 + y2) * cr
        if abs(a) < 1e-9:
            return sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n
        a *= 0.5
        return cx / (6 * a), cy / (6 * a)

    # ------------------------------------------------------- Zeichnen
    def label(self, x, y, text, col, tag, size=10):
        c = self.canvas
        t = c.create_text(x, y, text=text, fill=col, tag=tag,
                          font=("Segoe UI", size, "bold"))
        bb = c.bbox(t)
        r = c.create_rectangle(bb[0] - 3, bb[1] - 1, bb[2] + 3, bb[3] + 1,
                               fill="white", outline=col, tag=tag)
        c.tag_raise(t, r)

    def draw_meas(self, pts, kind, selected=False, tag="ov", color=None):
        c = self.canvas
        col = color or COL[kind]
        wd = 3 if selected else 2
        sp = [self.to_screen(p) for p in pts]
        flat = [v for p in sp for v in p]
        if selected:   # gelbe Hervorhebung unter der eigentlichen Linie
            if kind == "area" and len(sp) >= 3:
                c.create_line(*flat, *sp[0], fill=COL["sel"], width=wd + 6, tag=tag)
            elif len(sp) >= 2:
                c.create_line(*flat, fill=COL["sel"], width=wd + 6, tag=tag)
        if kind == "area" and len(sp) >= 3:
            c.create_polygon(*flat, fill=col, stipple="gray25", outline="", tag=tag)
            c.create_line(*flat, *sp[0], fill=col, width=wd, tag=tag)
        elif len(sp) >= 2:
            c.create_line(*flat, fill=col, width=wd, tag=tag)
        for x, y in sp:
            if selected:   # eckige Griffe: Knoten lassen sich verschieben
                c.create_rectangle(x - 5, y - 5, x + 5, y + 5, fill="white",
                                   outline=col, width=2, tag=tag)
            else:
                c.create_oval(x - 3, y - 3, x + 3, y + 3, fill="white", outline=col,
                              width=2, tag=tag)
        if not self.m_per_pt:
            return
        if kind == "dist" and len(pts) >= 2:
            if len(pts) > 2:
                for a, b in zip(pts, pts[1:]):
                    mx, my = self.to_screen(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))
                    self.label(mx, my - 12, f"{fmt(self.seg(a, b))} m", col, tag, 9)
                x, y = sp[-1]
                self.label(x + 14, y + 16, f"Σ {fmt(self.path_len(pts))} m", col, tag)
            else:
                mx, my = (sp[0][0] + sp[1][0]) / 2, (sp[0][1] + sp[1][1]) / 2
                self.label(mx, my - 14, f"{fmt(self.path_len(pts))} m", col, tag)
        elif kind == "area" and len(pts) >= 3:
            cx, cy = self.to_screen(self.centroid(pts))
            if is_crossed(pts):
                cx = sum(p[0] for p in sp) / len(sp)
                cy = sum(p[1] for p in sp) / len(sp)
                self.label(cx, cy, "⚠ Linien überkreuzt", "#b91c1c", tag)
            else:
                self.label(cx, cy, f"{fmt(self.poly_area(pts))} m²", col, tag)

    def redraw_overlay(self):
        c = self.canvas
        c.delete("ov")
        c.delete("pv")
        if not self.doc:
            return
        for i, m in enumerate(self.meas):
            if m["page"] == self.page_no:
                self.draw_meas(m["pts"], m["type"], i == self.sel, "ov", m.get("color"))
        if self.cur:
            self.draw_meas(self.cur, self.mode.get(), False, "ov")

    # ------------------------------------------------------- Fangen
    def snap(self, sx, sy, shift, skip=None, ref=None):
        px, py = self.to_pdf(sx, sy)
        best = None
        cand = list(self.cur)
        for mi, m in enumerate(self.meas):
            if m["page"] == self.page_no:
                for pi, p in enumerate(m["pts"]):
                    if skip != (mi, pi):
                        cand.append(p)
        for p in cand:
            qx, qy = self.to_screen(p)
            d = math.hypot(qx - sx, qy - sy)
            if d < 10 and (best is None or d < best[0]):
                best = (d, p)
        if best:
            return best[1], True
        if ref is None and self.cur:
            ref = self.cur[-1]
        if shift and ref:
            lx, ly = ref
            if abs(px - lx) > abs(py - ly):
                py = ly
            else:
                px = lx
        return (px, py), False

    def hit_vertex(self, sx, sy):
        """(Messung, Knoten) unter dem Mauszeiger oder None."""
        best = None
        for mi, m in enumerate(self.meas):
            if m["page"] != self.page_no:
                continue
            for pi, p in enumerate(m["pts"]):
                x, y = self.to_screen(p)
                d = math.hypot(x - sx, y - sy) - (3 if mi == self.sel else 0)
                if d <= 9 and (best is None or d < best[0]):
                    best = (d, (mi, pi))
        return best[1] if best else None

    # ------------------------------------------------------- Mausereignisse
    def on_motion(self, e):
        c = self.canvas
        c.delete("pv")
        if not self.doc:
            return
        m = self.mode.get()
        if m == "hand":
            if not self.vdrag and not self.pan:
                self.canvas.config(cursor="hand2" if self.hit_vertex(e.x, e.y) else "fleur")
            return
        pt, snapped = self.snap(e.x, e.y, bool(e.state & 1))
        if self.cur:
            self.draw_meas(self.cur + [pt], m, False, "pv")
        if snapped:
            x, y = self.to_screen(pt)
            c.create_oval(x - 7, y - 7, x + 7, y + 7, outline=COL["snap"], width=2, tag="pv")

    def on_click(self, e):
        self.canvas.focus_set()
        self.last_click = (e.x, e.y)
        if not self.doc:
            return
        m = self.mode.get()
        if m == "hand":
            v = self.hit_vertex(e.x, e.y)
            if v:                      # Knotenpunkt greifen
                self.vdrag = v
                if self.sel != v[0]:
                    self.sel = v[0]
                    self.tree.selection_set(str(v[0]))
                self.redraw_overlay()
                return
            self.pan = (e.x, e.y)
            self.press = (e.x, e.y)
            return
        if m in ("dist", "area") and self.m_per_pt is None:
            self.need_scale()
            return
        pt, snapped = self.snap(e.x, e.y, bool(e.state & 1))
        if m == "area" and len(self.cur) >= 3 and snapped and pt == self.cur[0]:
            self.finish()
            return
        if self.cur and pt == self.cur[-1]:
            return
        self.cur.append(pt)
        if m == "calib" and len(self.cur) == 2:
            self.finish_calib()
            return
        self.redraw_overlay()
        self.on_motion(e)

    def on_double(self, e):
        m = self.mode.get()
        if m in ("dist", "area") and self.last_click:
            # Mit der Klickposition vergleichen, nicht mit dem gesetzten Punkt:
            # der kann durch Einrasten oder Shift woanders liegen.
            lx, ly = self.last_click
            if math.hypot(e.x - lx, e.y - ly) <= 6:
                if self.cur:   # leer = der erste Klick hat die Fläche schon geschlossen
                    self.finish()
                return
        self.on_click(e)   # schnelle Folge-Klicks nicht verlieren

    def on_drag(self, e):
        if self.vdrag:
            mi, pi = self.vdrag
            pts = self.meas[mi]["pts"]
            ref = pts[pi - 1] if pi > 0 else (pts[1] if len(pts) > 1 else None)
            pts[pi], _ = self.snap(e.x, e.y, bool(e.state & 1), skip=(mi, pi), ref=ref)
            self.redraw_overlay()
            return
        if not self.pan:
            return
        dx, dy = e.x - self.pan[0], e.y - self.pan[1]
        self.pan = (e.x, e.y)
        self.ox += dx
        self.oy += dy
        self.canvas.move("all", dx, dy)
        self.schedule_render(120)

    def on_release(self, e):
        if self.vdrag:
            i = self.vdrag[0]
            self.vdrag = None
            self.refresh_list()
            self.redraw_overlay()
            self.warn_crossed(i)
            return
        self.pan = None
        pr, self.press = self.press, None
        if pr and self.mode.get() == "hand" and math.hypot(e.x - pr[0], e.y - pr[1]) < 4:
            i = self.hit(e.x, e.y)
            if i is not None:
                self.sel = i
                self.tree.selection_set(str(i))
                self.tree.see(str(i))
                self.redraw_overlay()

    @staticmethod
    def _seg_dist(px, py, a, b):
        dx, dy = b[0] - a[0], b[1] - a[1]
        l2 = dx * dx + dy * dy
        t = 0 if l2 == 0 else max(0, min(1, ((px - a[0]) * dx + (py - a[1]) * dy) / l2))
        return math.hypot(px - (a[0] + t * dx), py - (a[1] + t * dy))

    def hit(self, sx, sy):
        """Index der Messung unter dem Mauszeiger (oder None)."""
        for i in range(len(self.meas) - 1, -1, -1):
            m = self.meas[i]
            if m["page"] != self.page_no:
                continue
            sp = [self.to_screen(p) for p in m["pts"]]
            edges = list(zip(sp, sp[1:]))
            if m["type"] == "area":
                edges.append((sp[-1], sp[0]))
            if any(self._seg_dist(sx, sy, a, b) <= 8 for a, b in edges):
                return i
            if m["type"] == "area":   # Klick in die Fläche
                inside = False
                for (x1, y1), (x2, y2) in edges:
                    if (y1 > sy) != (y2 > sy) and \
                            sx < (x2 - x1) * (sy - y1) / (y2 - y1) + x1:
                        inside = not inside
                if inside:
                    return i
        return None

    def on_tree_double(self, e):
        if self.tree.identify_row(e.y):
            self.change_color()

    def set_color(self, hexc):
        if self.sel is None or self.sel >= len(self.meas):
            messagebox.showinfo("Farbe", "Bitte zuerst eine Messung auswählen "
                                         "(in der Liste oder im Plan anklicken).")
            return
        if hexc:
            self.meas[self.sel]["color"] = hexc
        else:
            self.meas[self.sel].pop("color", None)
        self.refresh_list()
        self.redraw_overlay()

    def change_color(self):
        if self.sel is None or self.sel >= len(self.meas):
            self.set_color("#000000")   # zeigt den Hinweis
            return
        m = self.meas[self.sel]
        _, hexc = colorchooser.askcolor(color=m.get("color") or COL[m["type"]],
                                        title="Farbe wählen", parent=self.root)
        if hexc:
            self.set_color(hexc)

    def on_wheel(self, e):
        if not self.doc:
            return
        up = getattr(e, "delta", 0) > 0 or getattr(e, "num", 0) == 4
        f = 1.15 if up else 1 / 1.15
        nz = min(max(self.zoom * f, 0.02), 60.0)
        f = nz / self.zoom
        self.ox = e.x - (e.x - self.ox) * f
        self.oy = e.y - (e.y - self.oy) * f
        self.zoom = nz
        self.schedule_render(25)

    # ------------------------------------------------------- Modi / Aktionen
    def on_mode(self):
        self.cur = []
        m = self.mode.get()
        self.canvas.config(cursor="fleur" if m == "hand" else "crosshair")
        self.set_status(HINTS[m])
        self.redraw_overlay()

    def set_status(self, text):
        self.status.config(text=text)

    def cancel(self):
        self.cur = []
        self.redraw_overlay()

    def undo_point(self):
        if self.cur:
            self.cur.pop()
            self.redraw_overlay()

    def finish(self):
        m = self.mode.get()
        need = {"dist": 2, "area": 3}.get(m)
        if need and len(self.cur) >= need:
            self.meas.append({"type": m, "page": self.page_no, "pts": list(self.cur)})
            self.sel = len(self.meas) - 1
            self.cur = []
            self.refresh_list()
            self.tree.selection_set(str(self.sel))
            self.tree.see(str(self.sel))
            self.redraw_overlay()
            self.warn_crossed(self.sel)
            return
        self.redraw_overlay()

    def warn_crossed(self, i):
        m = self.meas[i]
        if m["type"] == "area" and is_crossed(m["pts"]):
            messagebox.showwarning(
                "Linien überkreuzt",
                f"Bei Fläche Nr. {i + 1} überkreuzen sich die Linien. Der Flächeninhalt "
                "lässt sich so nicht richtig berechnen und zählt nicht zur Summe.\n\n"
                "Bitte ziehe die Eckpunkte mit dem Werkzeug „Verschieben“ zurecht "
                "oder miss die Fläche neu.")

    # ------------------------------------------------------- Maßstab
    def need_scale(self):
        r = messagebox.askyesnocancel(
            "Maßstab festlegen",
            "Es ist noch kein Maßstab festgelegt.\n\n"
            "Ja = Maßstab eingeben (z. B. 1:100)\n"
            "Nein = an einer bekannten Strecke kalibrieren")
        if r is True:
            self.set_ratio()
        elif r is False:
            self.mode.set("calib")
            self.on_mode()

    def set_ratio(self):
        if not self.doc:
            messagebox.showinfo("Hinweis", "Bitte zuerst einen Plan öffnen.")
            return
        if self.is_image:
            if messagebox.askyesno(
                    "Maßstab bei Bildern",
                    "Bei JPG/PNG-Dateien ist die Papiergröße unbekannt – ein Maßstab "
                    "1:… ist daher nicht zuverlässig (Fotos/Scans haben keine feste "
                    "Größe).\n\nStattdessen an einer bekannten Strecke kalibrieren?"):
                self.mode.set("calib")
                self.on_mode()
                return
        x = simpledialog.askinteger(
            "Maßstab", "Maßstab 1 : ?\n\n(gilt nur, wenn das PDF im Originalpapierformat "
                       "vorliegt – sonst lieber kalibrieren)",
            initialvalue=100, minvalue=1, maxvalue=100000, parent=self.root)
        if not x:
            return
        self.m_per_pt = MM_PER_PT / 1000.0 * x
        self.scale_src = "eingegeben"
        self.after_scale_change()

    def finish_calib(self):
        a, b = self.cur[:2]
        self.cur = []
        d = math.hypot(a[0] - b[0], a[1] - b[1])
        self.redraw_overlay()
        if d < 1e-6:
            return
        # Referenzlinie kurz anzeigen
        self.draw_meas([a, b], "calib", False, "pv")
        self.root.update_idletasks()
        s = simpledialog.askstring(
            "Maßstab kalibrieren",
            "Reale Länge dieser Strecke:\n(z. B. 5,25 m · 520 cm · 5250 mm; ohne Einheit = Meter)",
            parent=self.root)
        self.canvas.delete("pv")
        if not s:
            return
        meters = parse_length(s)
        if not meters or meters <= 0:
            messagebox.showerror("Fehler", "Eingabe nicht verständlich.")
            return
        self.m_per_pt = meters / d
        self.scale_src = "kalibriert"
        self.after_scale_change()
        self.mode.set("dist")
        self.on_mode()

    def after_scale_change(self):
        self.update_scale_label()
        self.refresh_list()
        self.redraw_overlay()

    def update_scale_label(self):
        if self.m_per_pt:
            x = self.m_per_pt / (MM_PER_PT / 1000.0)
            self.scale_lbl.config(
                text=f"Maßstab ({self.scale_src}): ≈ 1:{fmt(x, 1 if x < 100 else 0)}",
                foreground="#15803d")
        else:
            self.scale_lbl.config(text="Maßstab: nicht gesetzt", foreground="#b91c1c")

    # ------------------------------------------------------- Liste
    def describe(self, m):
        if not self.m_per_pt:
            return ("Strecke" if m["type"] == "dist" else "Fläche"), "–"
        if m["type"] == "dist":
            return "Strecke", f"{fmt(self.path_len(m['pts']))} m"
        if is_crossed(m["pts"]):
            return "Fläche", "⚠ überkreuzt"
        return "Fläche", (f"{fmt(self.poly_area(m['pts']))} m²   "
                          f"(U {fmt(self.path_len(m['pts'], True))} m)")

    def refresh_list(self):
        self.tree.delete(*self.tree.get_children())
        sl = sa = 0.0
        for i, m in enumerate(self.meas):
            typ, txt = self.describe(m)
            tags = ()
            if m.get("color"):
                self.tree.tag_configure(f"c{i}", foreground=m["color"])
                tags = (f"c{i}",)
            self.tree.insert("", "end", iid=str(i), tags=tags,
                             values=(f"{i + 1}  {typ}", txt, m["page"] + 1))
            if self.m_per_pt:
                if m["type"] == "dist":
                    sl += self.path_len(m["pts"])
                elif not is_crossed(m["pts"]):
                    sa += self.poly_area(m["pts"])
        if self.meas and self.m_per_pt:
            self.sum_lbl.config(text=f"Σ Strecken: {fmt(sl)} m\nΣ Flächen:  {fmt(sa)} m²")
        else:
            self.sum_lbl.config(text="")
        if self.sel is not None and self.sel < len(self.meas):
            self.tree.selection_set(str(self.sel))

    def on_tree_select(self, e):
        s = self.tree.selection()
        if not s:
            return
        i = int(s[0])
        self.sel = i
        if self.meas[i]["page"] != self.page_no:
            self.goto_page(self.meas[i]["page"])
        else:
            self.redraw_overlay()

    def delete_sel(self):
        if self.sel is None or self.sel >= len(self.meas):
            return
        del self.meas[self.sel]
        self.sel = None
        self.refresh_list()
        self.redraw_overlay()

    def delete_all(self):
        if self.meas and messagebox.askyesno("Alle löschen", "Alle Messungen löschen?"):
            self.meas, self.sel = [], None
            self.refresh_list()
            self.redraw_overlay()

    def export_csv(self):
        if not self.meas or not self.m_per_pt:
            messagebox.showinfo("Export", "Keine Messungen (oder kein Maßstab) vorhanden.")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".csv", filetypes=[("CSV (Excel)", "*.csv")],
            initialfile="messungen.csv")
        if not path:
            return
        rows = [["Nr", "Typ", "Seite", "Länge (m)", "Fläche (m²)", "Umfang (m)"]]
        for i, m in enumerate(self.meas, 1):
            if m["type"] == "dist":
                rows.append([i, "Strecke", m["page"] + 1, num(self.path_len(m["pts"])), "", ""])
            else:
                area = "überkreuzt" if is_crossed(m["pts"]) else num(self.poly_area(m["pts"]))
                rows.append([i, "Fläche", m["page"] + 1, "", area,
                             num(self.path_len(m["pts"], True))])
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                csv.writer(f, delimiter=";").writerows(rows)
        except OSError as ex:
            hint = ("Die Datei ist vermutlich noch in Excel geöffnet. Bitte dort schließen "
                    "und erneut exportieren.\n\n" if isinstance(ex, PermissionError) else "")
            messagebox.showerror("Export fehlgeschlagen", f"{hint}{ex}")
            return
        messagebox.showinfo("Export", f"Gespeichert:\n{path}")


def main():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass
    root = tk.Tk()
    app = App(root)
    app.render()
    if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
        f = sys.argv[1]
        if f.lower().endswith(".gmp"):
            root.after(200, lambda: app.open_project(f))
        else:
            root.after(200, lambda: app.open_pdf(f))
    root.mainloop()


if __name__ == "__main__":
    main()
