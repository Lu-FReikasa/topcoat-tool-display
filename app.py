#!/usr/bin/env python3
"""
Monitor-Steuerung fuer Windows: Fernseher ueber LGTV Companion, andere Bildschirme ueber DDC/CI.

LG-Teil:
  - LESEN    : LGTVcli.exe            -> ~0,2 s, unsichtbar am TV
  - SCHREIBEN: "LGTV Companion.exe"   -> feuert und wartet nicht (KEIN Haenger)

WICHTIG (hart erarbeitet):
  * Niemals mit LGTVcli schreiben. Der Wert wird gesetzt, aber der Prozess endet
    nie; verwaiste Prozesse belegen die Verbindungsplaetze des TV.
  * Haengt der Meldungsdienst des TV, wirkt kein Schreibbefehl mehr direkt.
    Einziges Gegenmittel: Fernseher stromlos neu starten.

Geraeteangaben stehen in config.json (lokal), nicht im Code.
"""

import json
import os
import queue
import socket
import subprocess
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox

import ddc
import monitor
import theme
from ddc_panel import DdcTab

# ---------------------------------------------------------------- Konfiguration

HIER = os.path.dirname(os.path.abspath(__file__))
KONFIG = monitor.lade_konfiguration(os.path.join(HIER, "config.json"))

PROGRAMM_DIR = KONFIG["lg"]["programm_dir"]
CLI = os.path.join(PROGRAMM_DIR, "LGTVcli.exe")          # nur lesen
APP = os.path.join(PROGRAMM_DIR, "LGTV Companion.exe")   # nur schreiben
GERAET = KONFIG["lg"]["geraet"]
TV_IP = KONFIG["lg"]["ip"]

POLL_SEKUNDEN = 6
SCHREIB_PAUSE = 0.8
BESTAETIGUNG_VERSUCHE = 8
PRESET_DATEI = os.path.join(HIER, "presets.json")

NO_WINDOW = 0x08000000 if os.name == "nt" else 0

REGLER = [
    ("backlight",        "OLED-Pixelhelligkeit",     0, 100),
    ("contrast",         "Kontrast",                 0, 100),
    ("brightness",       "Helligkeit (Schwarzwert)", 0, 100),
    ("color",            "Farbsättigung",            0, 100),
    ("sharpness",        "Schärfe",                  0, 50),
    ("colorTemperature", "Farbtemperatur",         -50, 50),
]

AUSWAHL = [
    ("pictureMode", "Bildmodus", [
        "normal", "vivid", "eco", "cinema", "sports", "game", "filmMaker",
        "expert1", "expert2", "photo", "hdrStandard", "hdrVivid", "hdrCinema",
        "hdrCinemaBright", "hdrFilmMaker", "hdrGame", "hdrEffect",
        "dolbyHdrStandard", "dolbyHdrVivid", "dolbyHdrCinema",
        "dolbyHdrCinemaBright", "dolbyHdrGame",
    ]),
    ("peakBrightness",        "Spitzenhelligkeit",     ["off", "low", "medium", "high"]),
    ("energySaving",          "Energiesparen",         ["auto", "off", "min", "med", "max", "screen_off"]),
    ("hdrDynamicToneMapping", "HDR-Tonemapping",       ["on", "off", "HGIG"]),
    ("gamma",                 "Gamma (nur SDR aktiv)", ["low", "medium", "mediumHavingLevel", "high1", "high2"]),
    ("colorGamut",            "Farbraum",              ["auto", "extended", "wide", "srgb", "native"]),
    ("dynamicContrast",       "Dynamischer Kontrast",  ["off", "low", "medium", "high"]),
    ("dynamicColor",          "Dynamische Farbe",      ["off", "low", "medium", "high"]),
    ("smoothGradation",       "Rauschglättung",        ["off", "low", "medium", "high"]),
    ("superResolution",       "Schärfeverstärkung",    ["off", "low", "medium", "high"]),
    ("noiseReduction",        "Rauschunterdrückung",   ["auto", "off", "low", "medium", "high"]),
    ("mpegNoiseReduction",    "MPEG-Rauschunterdr.",   ["auto", "off", "low", "medium", "high"]),
    ("realCinema",            "Real Cinema",           ["off", "on"]),
    ("eyeComfortMode",        "Augenkomfort",          ["off", "on"]),
]

REGLER_KEYS = [k for k, *_ in REGLER]
ALLE_KEYS = REGLER_KEYS + [k for k, *_ in AUSWAHL]
BESCHRIFTUNG = {k: t for k, t, *_ in REGLER}
BESCHRIFTUNG.update({k: t for k, t, _ in AUSWAHL})

STANDARD_PRESETS = {
    # "_ddc": {pnp id or "*": {VCP code (decimal): value}}; 16 = brightness
    "Tag":   {"backlight": 80, "_ddc": {"*": {"16": 100}}},
    "Abend": {"backlight": 60, "_ddc": {"*": {"16": 50}}},
    "Nacht": {"backlight": 25, "_ddc": {"*": {"16": 15}}},
    "Film":  {"backlight": 15, "peakBrightness": "high", "_ddc": {"*": {"16": 30}}},
}

# ------------------------------------------------------------------- TV-Zugriff


class Tv:
    """Kapselt beide Programme. Geschrieben wird ausschliesslich ueber APP."""

    def __init__(self):
        self.letzte_lesedauer = None

    def lese(self, keys):
        t0 = time.time()
        try:
            p = subprocess.run(
                [CLI, "-get_system_settings", "picture", json.dumps(keys), GERAET],
                capture_output=True, text=True, timeout=15, creationflags=NO_WINDOW,
            )
        except subprocess.TimeoutExpired:
            self.aufraeumen()
            raise RuntimeError("Zeitüberschreitung beim Lesen (Prozesse aufgeräumt)")
        self.letzte_lesedauer = time.time() - t0
        roh = (p.stdout or "").strip()
        try:
            daten = json.loads(roh)
        except json.JSONDecodeError:
            raise RuntimeError(f"Unlesbare Antwort: {roh[:160]}")
        eintrag = daten.get(GERAET, {})
        if "error" in eintrag:
            raise RuntimeError(f"TV meldet: {eintrag['error']}")
        settings = eintrag.get("payload", {}).get("settings", {})
        return {k: ("" if v is None else v) for k, v in settings.items()}

    def schreibe(self, werte):
        subprocess.Popen([APP, "-settings_picture",
                          json.dumps(werte, separators=(",", ":")), GERAET],
                         creationflags=NO_WINDOW)

    def befehl(self, *argumente):
        subprocess.Popen([APP, *argumente, GERAET], creationflags=NO_WINDOW)

    @staticmethod
    def aufraeumen():
        if os.name != "nt":
            return 0
        liste = subprocess.run(["tasklist", "/FI", "IMAGENAME eq LGTVcli.exe"],
                               capture_output=True, text=True, creationflags=NO_WINDOW)
        anzahl = (liste.stdout or "").count("LGTVcli.exe")
        if anzahl:
            subprocess.run(["taskkill", "/F", "/IM", "LGTVcli.exe"],
                           capture_output=True, creationflags=NO_WINDOW)
        return anzahl

    @staticmethod
    def erreichbar():
        try:
            with socket.create_connection((TV_IP, 3000), timeout=2):
                return True
        except OSError:
            return False


# ------------------------------------------------------------------ Oberflaeche


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Monitore")
        self.geometry("1180x860")
        self.minsize(1150, 780)

        self.schriften = theme.anwenden(self)
        self.tv = Tv()
        self.ist = {}
        self.regler = {}          # key -> (DoubleVar, StringVar, Statuslabel)
        self.auswahl = {}         # key -> (StringVar, Statuslabel)
        self.schreib_queue = queue.Queue()
        self.meldungen = queue.Queue()
        self.pending = set()
        self.debounce = {}
        self.presets = self._presets_laden()
        self.stoppen = threading.Event()

        self._baue_oberflaeche()
        threading.Thread(target=self._worker, daemon=True).start()
        self.after(150, self._meldungen_abarbeiten)
        self.after(250, self.status_lesen)
        self.after(POLL_SEKUNDEN * 1000, self._takt)
        self.protocol("WM_DELETE_WINDOW", self._beenden)

    # --- Aufbau ------------------------------------------------------------
    def _baue_oberflaeche(self):
        kopf = ttk.Frame(self, padding=(20, 16, 20, 10))
        kopf.pack(fill="x")

        links = ttk.Frame(kopf)
        links.pack(side="left")
        ttk.Label(links, text="Monitore", style="Titel.TLabel").pack(anchor="w")
        self.lbl_modus = ttk.Label(links, text="Bildmodus: –", style="Muted.TLabel")
        self.lbl_modus.pack(anchor="w", pady=(2, 0))

        rechts = ttk.Frame(kopf)
        rechts.pack(side="right")
        zeile = ttk.Frame(rechts)
        zeile.pack(anchor="e")
        self.punkt = tk.Canvas(zeile, width=10, height=10, highlightthickness=0,
                               bg=theme.BG)
        self.punkt.pack(side="left", padx=(0, 6))
        self.punkt_id = self.punkt.create_oval(1, 1, 9, 9, fill=theme.MUTED, outline="")
        self.lbl_verbindung = ttk.Label(zeile, text=TV_IP, style="Muted.TLabel")
        self.lbl_verbindung.pack(side="left", padx=(0, 14))
        ttk.Button(zeile, text="Neu einlesen", style="Accent.TButton",
                   command=self.alles_lesen).pack(side="left")
        ttk.Button(zeile, text="Aufräumen",
                   command=self.aufraeumen_klick).pack(side="left", padx=(8, 0))

        fuss = ttk.Frame(self, padding=(20, 0, 20, 12))
        fuss.pack(fill="x", side="bottom")
        self.statusleiste = ttk.Label(fuss, text="bereit", style="Muted.TLabel")
        self.statusleiste.pack(side="left")

        seite = ttk.Frame(self, padding=(0, 14))
        seite.pack(side="right", fill="y", padx=(0, 20))
        self._baue_presets(seite)

        buch = ttk.Notebook(self)
        buch.pack(fill="both", expand=True, padx=(20, 16), pady=(4, 8))
        bild = ttk.Frame(buch, padding=(0, 14))
        buch.add(bild, text="  Fernseher  ")
        self._baue_bild(bild)
        self.ddc_tabs = []
        for kennung, name in ddc.liste():
            if kennung in KONFIG["ddc_ausblenden"]:
                continue
            tab = DdcTab(buch, kennung, name, self._protokolliere)
            buch.add(tab, text=f"  {name}  ")
            self.ddc_tabs.append(tab)
        prot = ttk.Frame(buch, padding=(0, 14))
        buch.add(prot, text="  Schreibvorgänge  ")
        self._baue_protokoll(prot)

    def _karte(self, eltern, titel, **pack):
        aussen = ttk.Frame(eltern, style="Card.TFrame", padding=(16, 12, 16, 16))
        aussen.pack(**pack)
        ttk.Label(aussen, text=titel.upper(), style="Sektion.TLabel").pack(anchor="w",
                                                                          pady=(0, 10))
        return aussen

    def _baue_bild(self, eltern):
        links = ttk.Frame(eltern)
        links.pack(side="left", fill="both", expand=True)

        karte = self._karte(links, "Regler", fill="x")
        gitter = ttk.Frame(karte, style="Card.TFrame")
        gitter.pack(fill="x")
        for zeile, (key, text, lo, hi) in enumerate(REGLER):
            ttk.Label(gitter, text=text, style="Card.TLabel", width=24).grid(
                row=zeile, column=0, sticky="w", pady=6)
            var = tk.DoubleVar(value=lo)
            anzeige = tk.StringVar(value="–")
            skala = ttk.Scale(gitter, from_=lo, to=hi, variable=var, length=340,
                              command=lambda _v, k=key: self._regler_bewegt(k))
            skala.grid(row=zeile, column=1, sticky="we", padx=10)
            ttk.Label(gitter, textvariable=anzeige, style="Wert.TLabel",
                      width=5, anchor="e").grid(row=zeile, column=2)
            status = ttk.Label(gitter, text="", style="Card.TLabel", width=3,
                               anchor="center")
            status.grid(row=zeile, column=3)
            self.regler[key] = (var, anzeige, status)
        gitter.columnconfigure(1, weight=1)

        karte2 = self._karte(links, "Auswahl", fill="both", expand=True, pady=(14, 0))
        gitter2 = ttk.Frame(karte2, style="Card.TFrame")
        gitter2.pack(fill="both", expand=True)
        for i, (key, text, werte) in enumerate(AUSWAHL):
            zeile, spalte = i // 2, (i % 2) * 3
            ttk.Label(gitter2, text=text, style="Card.TLabel", width=22).grid(
                row=zeile, column=spalte, sticky="w", pady=5)
            var = tk.StringVar()
            box = ttk.Combobox(gitter2, textvariable=var, values=werte,
                               state="readonly", width=20)
            box.grid(row=zeile, column=spalte + 1, sticky="w", padx=(6, 10))
            box.bind("<<ComboboxSelected>>", lambda _e, k=key: self._auswahl_geaendert(k))
            status = ttk.Label(gitter2, text="", style="Card.TLabel", width=3,
                               anchor="center")
            status.grid(row=zeile, column=spalte + 2, sticky="w", padx=(0, 20))
            self.auswahl[key] = (var, status)

    def _baue_presets(self, rechts):
        pr = self._karte(rechts, "Voreinstellungen", fill="x")
        self.preset_liste = tk.Listbox(
            pr, height=9, width=26, exportselection=False, activestyle="none",
            bg=theme.SURFACE2, fg=theme.FG, selectbackground=theme.ACCENT,
            selectforeground="#14121c", highlightthickness=0, borderwidth=0,
            font=self.schriften["normal"])
        self.preset_liste.pack(fill="x")
        self._presets_anzeigen()
        ttk.Button(pr, text="Anwenden", style="Accent.TButton",
                   command=self.preset_anwenden).pack(fill="x", pady=(10, 4))
        ttk.Button(pr, text="Aktuelle Werte speichern",
                   command=self.preset_speichern).pack(fill="x", pady=2)
        ttk.Button(pr, text="Löschen", command=self.preset_loeschen).pack(fill="x", pady=2)

        hinweis = self._karte(rechts, "Am LG nicht steuerbar", fill="x", pady=(14, 0))
        ttk.Label(hinweis, justify="left", style="CardMuted.TLabel",
                  text="VRR / FreeSync\nALLM (Sofortige Spielreaktion)\nPC-Modus, UHD Deep Color\n"
                       "TruMotion, Schwarzverstärker\nKI-Bild, KI-Helligkeit\n\n"
                       "LG gibt diese für Fremd-\nprogramme nicht frei –\n"
                       "nur per Fernbedienung.").pack(anchor="w")

    def _baue_protokoll(self, eltern):
        karte = self._karte(eltern, "Kontrolle jedes Schreibvorgangs",
                            fill="both", expand=True)
        ttk.Label(karte, justify="left", style="CardMuted.TLabel", text=
                  "Jeder gesendete Wert wird zurückgelesen. „nicht bestätigt“ heißt: Der Fernseher hat ihn nicht "
                  "übernommen –\ndann hängt meist sein Meldungsdienst. Gegenmittel: Fernseher stromlos neu starten "
                  "(Stecker ziehen, 30 s warten).").pack(anchor="w", pady=(0, 12))

        spalten = ("zeit", "einstellung", "wert", "ergebnis", "dauer")
        kopf = ("Zeit", "Einstellung", "Wert", "Ergebnis", "Dauer")
        breite = (72, 210, 130, 330, 70)
        huelle = ttk.Frame(karte, style="Card.TFrame")
        huelle.pack(fill="both", expand=True)
        self.tabelle = ttk.Treeview(huelle, columns=spalten, show="headings", height=16)
        for s, t, w in zip(spalten, kopf, breite):
            self.tabelle.heading(s, text=t)
            self.tabelle.column(s, width=w, anchor="w")
        rollbalken = ttk.Scrollbar(huelle, orient="vertical", command=self.tabelle.yview)
        self.tabelle.configure(yscrollcommand=rollbalken.set)
        self.tabelle.pack(side="left", fill="both", expand=True)
        rollbalken.pack(side="right", fill="y")
        self.tabelle.tag_configure("ok", foreground=theme.GREEN)
        self.tabelle.tag_configure("warn", foreground=theme.PINK)

    # --- Voreinstellungen --------------------------------------------------
    def _presets_laden(self):
        if os.path.exists(PRESET_DATEI):
            try:
                with open(PRESET_DATEI, "r", encoding="utf-8") as f:
                    return json.load(f)
            except (OSError, json.JSONDecodeError):
                pass
        return dict(STANDARD_PRESETS)

    def _presets_sichern(self):
        try:
            with open(PRESET_DATEI, "w", encoding="utf-8") as f:
                json.dump(self.presets, f, indent=2, ensure_ascii=False)
        except OSError as e:
            messagebox.showerror("Speichern fehlgeschlagen", str(e))

    def _presets_anzeigen(self):
        self.preset_liste.delete(0, tk.END)
        for name in self.presets:
            self.preset_liste.insert(tk.END, f"  {name}")

    def _gewaehlter_preset(self):
        auswahl = self.preset_liste.curselection()
        if not auswahl:
            self._status("Erst eine Voreinstellung auswählen")
            return None
        return self.preset_liste.get(auswahl[0]).strip()

    def preset_anwenden(self):
        name = self._gewaehlter_preset()
        if not name:
            return
        werte, ddc_werte = monitor.teile_preset(self.presets[name])
        for tab in self.ddc_tabs:
            tab.setze(monitor.werte_fuer(ddc_werte, tab.kennung))
        if not werte:
            return
        modus = werte.pop("pictureMode", None)
        self._schreiben(werte, sonderbefehl=("-picturemode", modus) if modus else None,
                        beschreibung=f"Voreinstellung „{name}“")

    def preset_speichern(self):
        dialog = tk.Toplevel(self, bg=theme.BG)
        dialog.title("Voreinstellung speichern")
        dialog.transient(self)
        dialog.resizable(False, False)
        dialog.grab_set()
        rahmen = ttk.Frame(dialog, padding=16)
        rahmen.pack()
        ttk.Label(rahmen, text="Name der Voreinstellung").pack(anchor="w", pady=(0, 6))
        var = tk.StringVar()
        eingabe = ttk.Entry(rahmen, textvariable=var, width=34)
        eingabe.pack()
        eingabe.focus()

        def sichern():
            name = var.get().strip()
            if name:
                self.presets[name] = {k: self._wert_fuer_preset(k) for k in ALLE_KEYS
                                      if self.ist.get(k) not in (None, "")}
                self.presets[name]["_ddc"] = {
                    tab.kennung: {str(c): w for c, w in tab.werte().items()}
                    for tab in self.ddc_tabs if tab.werte()}
                self._presets_sichern()
                self._presets_anzeigen()
                self._status(f"Voreinstellung „{name}“ gespeichert")
            dialog.destroy()

        ttk.Button(rahmen, text="Speichern", style="Accent.TButton",
                   command=sichern).pack(pady=(12, 0), fill="x")
        dialog.bind("<Return>", lambda _e: sichern())
        dialog.bind("<Escape>", lambda _e: dialog.destroy())

    def preset_loeschen(self):
        name = self._gewaehlter_preset()
        if not name:
            return
        if messagebox.askyesno("Löschen", f"Voreinstellung „{name}“ löschen?"):
            self.presets.pop(name, None)
            self._presets_sichern()
            self._presets_anzeigen()

    def _wert_fuer_preset(self, key):
        wert = self.ist.get(key, "")
        if key in REGLER_KEYS:
            try:
                return int(float(wert))
            except (TypeError, ValueError):
                return wert
        return wert

    # --- Eingaben ----------------------------------------------------------
    def _regler_bewegt(self, key):
        var, anzeige, _ = self.regler[key]
        wert = int(round(var.get()))
        anzeige.set(str(wert))
        alt = self.debounce.pop(key, None)
        if alt:
            self.after_cancel(alt)
        self.debounce[key] = self.after(500, lambda: self._schreiben({key: wert}))

    def _auswahl_geaendert(self, key):
        var, _ = self.auswahl[key]
        if key == "pictureMode":
            self._schreiben({}, sonderbefehl=("-picturemode", var.get()),
                            beschreibung=f"Bildmodus {var.get()}")
        else:
            self._schreiben({key: var.get()})

    def _protokolliere(self, einstellung, wert, ok):
        self.tabelle.insert("", 0, tags=("ok" if ok else "warn",), values=(
            time.strftime("%H:%M:%S"), einstellung, wert,
            "bestätigt" if ok else "nicht bestätigt", ""))

    def aufraeumen_klick(self):
        self._status(f"{self.tv.aufraeumen()} hängende LGTVcli-Prozesse beendet")

    # --- Schreiben: immer serialisiert ueber den Worker ---------------------
    def _schreiben(self, werte, sonderbefehl=None, beschreibung=None):
        keys = set(werte)
        if sonderbefehl and sonderbefehl[0] == "-picturemode":
            keys.add("pictureMode")
        for k in keys:
            self.pending.add(k)
            self._statuszeichen(k, "•", theme.ORANGE)
        self.schreib_queue.put((dict(werte), sonderbefehl, beschreibung))

    def _worker(self):
        letzter = 0.0
        while not self.stoppen.is_set():
            try:
                werte, sonderbefehl, beschreibung = self.schreib_queue.get(timeout=0.3)
            except queue.Empty:
                continue

            while True:  # schnelle Folgeaenderungen buendeln
                try:
                    w2, s2, b2 = self.schreib_queue.get_nowait()
                except queue.Empty:
                    break
                werte.update(w2)
                sonderbefehl = s2 or sonderbefehl
                beschreibung = b2 or beschreibung

            abstand = time.time() - letzter
            if abstand < SCHREIB_PAUSE:
                time.sleep(SCHREIB_PAUSE - abstand)

            t0 = time.time()
            try:
                if werte:
                    self.tv.schreibe(werte)
                if sonderbefehl:
                    if werte:
                        time.sleep(SCHREIB_PAUSE)
                    self.tv.befehl(*sonderbefehl)
            except OSError as e:
                self.meldungen.put(("fehler", str(e)))
                continue
            letzter = time.time()

            erwartet = {k: str(v) for k, v in werte.items()}
            if sonderbefehl and sonderbefehl[0] == "-picturemode":
                erwartet["pictureMode"] = sonderbefehl[1]

            offen = dict(erwartet)
            for _ in range(BESTAETIGUNG_VERSUCHE):
                time.sleep(0.7)
                try:
                    ist = self.tv.lese(list(offen))
                except RuntimeError as e:
                    self.meldungen.put(("fehler", str(e)))
                    break
                self.meldungen.put(("ist", ist))
                offen = {k: v for k, v in offen.items() if str(ist.get(k, "")) != v}
                if not offen:
                    break

            dauer = time.time() - t0
            for k, v in erwartet.items():
                self.meldungen.put(("ergebnis", (k, v, k not in offen, dauer)))
            if beschreibung:
                self.meldungen.put(("status", f"{beschreibung}: gesendet"))

    # --- GUI-Aktualisierung ------------------------------------------------
    def _meldungen_abarbeiten(self):
        while True:
            try:
                art, inhalt = self.meldungen.get_nowait()
            except queue.Empty:
                break
            if art == "ist":
                self._werte_uebernehmen(inhalt)
            elif art == "ergebnis":
                key, wert, ok, dauer = inhalt
                self.pending.discard(key)
                self._statuszeichen(key, "✓" if ok else "!", theme.GREEN if ok else theme.PINK)
                self.tabelle.insert("", 0, tags=("ok" if ok else "warn",), values=(
                    time.strftime("%H:%M:%S"),
                    BESCHRIFTUNG.get(key, key),
                    wert,
                    "bestätigt" if ok else "nicht bestätigt – hängt der Meldungsdienst am TV?",
                    f"{dauer:.1f} s",
                ))
            elif art == "status":
                self._status(inhalt)
            elif art == "fehler":
                self._status(f"Fehler: {inhalt}")
            elif art == "verbindung":
                farbe = theme.GREEN if inhalt else theme.PINK
                self.punkt.itemconfigure(self.punkt_id, fill=farbe)
        self.after(150, self._meldungen_abarbeiten)

    def _takt(self):
        if not self.pending:
            self.status_lesen()
        for tab in self.ddc_tabs:
            if tab.winfo_ismapped():   # only the visible tab: DDC is slow
                tab.lesen()
        self.after(POLL_SEKUNDEN * 1000, self._takt)

    def alles_lesen(self):
        self.status_lesen()
        for tab in self.ddc_tabs:
            tab.lesen()

    def status_lesen(self):
        def arbeit():
            try:
                werte = self.tv.lese(ALLE_KEYS)
            except RuntimeError as e:
                self.meldungen.put(("verbindung", False))
                self.meldungen.put(("fehler", str(e)))
                return
            self.meldungen.put(("verbindung", True))
            self.meldungen.put(("ist", werte))
            self.meldungen.put(("status", f"Status gelesen in {self.tv.letzte_lesedauer:.2f} s "
                                          f"um {time.strftime('%H:%M:%S')}"))
        threading.Thread(target=arbeit, daemon=True).start()

    def _werte_uebernehmen(self, werte):
        self.ist.update(werte)
        for key, wert in werte.items():
            if key in self.pending:
                continue
            if key in self.regler:
                var, anzeige, _ = self.regler[key]
                try:
                    var.set(float(wert))
                    anzeige.set(str(int(float(wert))))
                except (TypeError, ValueError):
                    anzeige.set("–")
            elif key in self.auswahl:
                var, _ = self.auswahl[key]
                var.set(str(wert))
        if werte.get("pictureMode"):
            self.lbl_modus.config(text=f"Bildmodus: {werte['pictureMode']}   ·   "
                                       "Werte gelten je Bildmodus (HDR und SDR getrennt)")

    def _statuszeichen(self, key, zeichen, farbe):
        if key in self.regler:
            self.regler[key][2].config(text=zeichen, foreground=farbe)
        elif key in self.auswahl:
            self.auswahl[key][1].config(text=zeichen, foreground=farbe)

    def _status(self, text):
        self.statusleiste.config(text=text)

    def _beenden(self):
        self.stoppen.set()
        self.destroy()


def main():
    fehlend = [p for p in (CLI, APP) if not os.path.exists(p)]
    if fehlend:
        raise SystemExit("Nicht gefunden: " + ", ".join(fehlend))
    App().mainloop()


if __name__ == "__main__":
    main()
