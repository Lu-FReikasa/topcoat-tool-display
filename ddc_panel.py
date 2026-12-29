"""Tab for one screen that is controlled over DDC/CI."""
import queue
import threading
from tkinter import ttk
import tkinter as tk

import ddc
import monitor
import theme

# VCP code, label. Input source (0x60) and power (0xD6) are left out on purpose:
# a wrong value there leaves a black screen.
REGLER = [
    (0x10, "Helligkeit"),
    (0x12, "Kontrast"),
    (0x16, "Rot-Anteil"),
    (0x18, "Grün-Anteil"),
    (0x1A, "Blau-Anteil"),
    (0x87, "Schärfe"),
    (0x62, "Lautstärke"),
]


class DdcTab(ttk.Frame):
    """Sliders for one screen. DDC is slow, so all of it runs on a worker thread."""

    def __init__(self, eltern, kennung, name, protokoll):
        super().__init__(eltern, padding=(0, 14))
        self.kennung, self.name = kennung, name
        self.protokoll = protokoll            # callback(label, value, ok)
        self.bildschirm = ddc.Bildschirm(kennung)
        self.ist = {}                         # code -> current value
        self.pending = set()
        self.debounce = {}
        self.liest = False
        self.auftraege = queue.Queue()
        self.meldungen = queue.Queue()

        karte = ttk.Frame(self, style="Card.TFrame", padding=(16, 12, 16, 16))
        karte.pack(fill="x")
        self.lbl_stand = ttk.Label(karte, text="wird gelesen …", style="CardMuted.TLabel")
        self.lbl_stand.pack(anchor="w", pady=(0, 10))
        gitter = ttk.Frame(karte, style="Card.TFrame")
        gitter.pack(fill="x")
        self.regler = {}
        for zeile, (code, text) in enumerate(REGLER):
            ttk.Label(gitter, text=text, style="Card.TLabel", width=18).grid(
                row=zeile, column=0, sticky="w", pady=6)
            var = tk.DoubleVar(value=0)
            anzeige = tk.StringVar(value="–")
            skala = ttk.Scale(gitter, from_=0, to=100, variable=var, length=340,
                              command=lambda _v, c=code: self._bewegt(c))
            skala.state(["disabled"])
            skala.grid(row=zeile, column=1, sticky="we", padx=10)
            ttk.Label(gitter, textvariable=anzeige, style="Wert.TLabel", width=5,
                      anchor="e").grid(row=zeile, column=2)
            status = ttk.Label(gitter, text="", style="Card.TLabel", width=3, anchor="center")
            status.grid(row=zeile, column=3)
            self.regler[code] = (var, anzeige, status, skala)
        gitter.columnconfigure(1, weight=1)

        threading.Thread(target=self._arbeiter, daemon=True).start()
        self.after(150, self._abholen)
        self.lesen()

    # --- public ---------------------------------------------------------
    def lesen(self):
        if not self.liest and not self.pending:
            self.liest = True
            self.auftraege.put(("lesen", None))

    def setze(self, werte):
        """{code: value} to write; codes this screen does not offer are skipped."""
        for code, wert in werte.items():
            if code not in self.regler or code not in self.ist:
                continue
            self.pending.add(code)
            self.regler[code][2].config(text="•", foreground=theme.ORANGE)
            self.auftraege.put(("schreiben", (code, wert)))

    def werte(self):
        return dict(self.ist)

    # --- worker ---------------------------------------------------------
    def _arbeiter(self):
        while True:
            art, inhalt = self.auftraege.get()
            try:
                if art == "lesen":
                    self.meldungen.put(("gelesen", self._alles_lesen()))
                else:
                    code, wert = inhalt
                    ok = monitor.schreibe(self.bildschirm, code, wert)
                    ist = monitor.lies(self.bildschirm, code)
                    self.meldungen.put(("geschrieben", (code, wert, ok, ist)))
            except OSError as e:
                self.meldungen.put(("fehler", str(e)))

    def _alles_lesen(self):
        # One probe with retries first: a silent monitor must not cost seven times that.
        if monitor.lies(self.bildschirm, REGLER[0][0]) is None:
            return {}
        antworten = {code: monitor.lies(self.bildschirm, code) for code, _ in REGLER}
        return {code: a for code, a in antworten.items() if a is not None}

    # --- GUI ------------------------------------------------------------
    def _bewegt(self, code):
        var, anzeige, _, _ = self.regler[code]
        wert = int(round(var.get()))
        anzeige.set(str(wert))
        alt = self.debounce.pop(code, None)
        if alt:
            self.after_cancel(alt)
        self.debounce[code] = self.after(300, lambda: self.setze({code: wert}))

    def _uebernehmen(self, code, antwort):
        var, anzeige, _, skala = self.regler[code]
        wert, maximum = antwort
        self.ist[code] = wert
        skala.state(["!disabled"])
        skala.configure(to=maximum)
        var.set(wert)
        anzeige.set(str(wert))

    def _abholen(self):
        while True:
            try:
                art, inhalt = self.meldungen.get_nowait()
            except queue.Empty:
                break
            if art == "gelesen":
                self.liest = False
                if not inhalt:
                    self.lbl_stand.config(text="Nicht erreichbar über DDC/CI. Neuer Versuch folgt.")
                    continue
                self.lbl_stand.config(text="Verbunden über DDC/CI")
                for code, antwort in inhalt.items():
                    if code not in self.pending:
                        self._uebernehmen(code, antwort)
            elif art == "geschrieben":
                code, wert, ok, ist = inhalt
                self.pending.discard(code)
                if ist is not None:
                    self._uebernehmen(code, ist)
                self.regler[code][2].config(text="✓" if ok else "!",
                                            foreground=theme.GREEN if ok else theme.PINK)
                self.protokoll(f"{self.name}: {dict(REGLER)[code]}", wert, ok)
            else:
                self.liest = False
                self.lbl_stand.config(text=f"Fehler: {inhalt}")
        self.after(150, self._abholen)
