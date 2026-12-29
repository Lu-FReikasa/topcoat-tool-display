"""Dunkles Farbschema, abgeleitet aus dem Windows-Akzent (violett) und den
Homarr-Boards der Infrastruktur (Primaer #9775fa, Sekundaer #f783ac)."""

import tkinter as tk
from tkinter import ttk

BG        = "#121218"   # Fensterhintergrund
SURFACE   = "#1a1a22"   # Karten
SURFACE2  = "#22222c"   # Eingabefelder, Tabellen
BORDER    = "#2e2e3a"
FG        = "#e8e8f0"
MUTED     = "#8b8b9e"
ACCENT    = "#9775fa"   # Homarr-Primaerfarbe
ACCENT_HI = "#b197fc"
ACCENT_LO = "#5f4bb6"
PINK      = "#f783ac"   # Homarr-Sekundaerfarbe
GREEN     = "#51cf66"
ORANGE    = "#ffa94d"

SCHRIFT   = "Segoe UI Variable Text"
SCHRIFT_ALT = "Segoe UI"
MONO      = "Cascadia Mono"


def anwenden(root):
    """Setzt das dunkle Schema auf alle ttk-Widgets. Gibt ein Schrift-Dict zurueck."""
    import tkinter.font as tkfont

    familien = set(tkfont.families(root))
    ui = SCHRIFT if SCHRIFT in familien else SCHRIFT_ALT
    mono = MONO if MONO in familien else "Consolas"
    schriften = {
        "titel":  (ui, 15, "bold"),
        "normal": (ui, 10),
        "klein":  (ui, 9),
        "label":  (ui, 9, "bold"),
        "wert":   (mono, 11, "bold"),
    }

    root.configure(bg=BG)
    stil = ttk.Style(root)
    stil.theme_use("clam")

    stil.configure(".", background=BG, foreground=FG, bordercolor=BORDER,
                   lightcolor=SURFACE, darkcolor=SURFACE, focuscolor=ACCENT,
                   font=schriften["normal"])

    stil.configure("TFrame", background=BG)
    stil.configure("Card.TFrame", background=SURFACE)
    stil.configure("TLabel", background=BG, foreground=FG)
    stil.configure("Card.TLabel", background=SURFACE, foreground=FG)
    stil.configure("Muted.TLabel", background=BG, foreground=MUTED, font=schriften["klein"])
    stil.configure("CardMuted.TLabel", background=SURFACE, foreground=MUTED,
                   font=schriften["klein"])
    stil.configure("Titel.TLabel", background=BG, foreground=FG, font=schriften["titel"])
    stil.configure("Wert.TLabel", background=SURFACE, foreground=ACCENT_HI,
                   font=schriften["wert"])
    stil.configure("Sektion.TLabel", background=SURFACE, foreground=MUTED,
                   font=schriften["label"])

    stil.configure("TLabelframe", background=SURFACE, bordercolor=BORDER,
                   relief="solid", borderwidth=1)
    stil.configure("TLabelframe.Label", background=SURFACE, foreground=MUTED,
                   font=schriften["label"])

    # Knoepfe: flach, Akzent beim Hauptknopf
    stil.configure("TButton", background=SURFACE2, foreground=FG, borderwidth=0,
                   padding=(12, 7), relief="flat")
    stil.map("TButton",
             background=[("pressed", BORDER), ("active", BORDER)],
             foreground=[("disabled", MUTED)])
    stil.configure("Accent.TButton", background=ACCENT, foreground="#14121c",
                   borderwidth=0, padding=(12, 7), font=schriften["label"])
    stil.map("Accent.TButton",
             background=[("pressed", ACCENT_LO), ("active", ACCENT_HI)])

    # Regler
    stil.configure("TScale", background=SURFACE, troughcolor=SURFACE2,
                   bordercolor=SURFACE2, lightcolor=ACCENT, darkcolor=ACCENT,
                   borderwidth=0)
    stil.map("TScale", background=[("active", SURFACE)],
             lightcolor=[("active", ACCENT_HI)], darkcolor=[("active", ACCENT_HI)])

    # Auswahlfelder
    stil.configure("TCombobox", fieldbackground=SURFACE2, background=SURFACE2,
                   foreground=FG, arrowcolor=MUTED, bordercolor=BORDER,
                   selectbackground=SURFACE2, selectforeground=FG, padding=(8, 5))
    stil.map("TCombobox",
             fieldbackground=[("readonly", SURFACE2), ("hover", BORDER)],
             bordercolor=[("focus", ACCENT)], arrowcolor=[("hover", ACCENT_HI)])
    root.option_add("*TCombobox*Listbox.background", SURFACE2)
    root.option_add("*TCombobox*Listbox.foreground", FG)
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
    root.option_add("*TCombobox*Listbox.selectForeground", "#14121c")
    root.option_add("*TCombobox*Listbox.borderWidth", 0)

    # Reiter
    stil.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(4, 8, 0, 0))
    stil.configure("TNotebook.Tab", background=BG, foreground=MUTED,
                   padding=(16, 9), borderwidth=0, font=schriften["label"])
    stil.map("TNotebook.Tab",
             background=[("selected", SURFACE)],
             foreground=[("selected", FG), ("active", ACCENT_HI)])

    # Tabelle
    stil.configure("Treeview", background=SURFACE2, fieldbackground=SURFACE2,
                   foreground=FG, bordercolor=BORDER, borderwidth=0, rowheight=27)
    stil.configure("Treeview.Heading", background=SURFACE, foreground=MUTED,
                   borderwidth=0, relief="flat", font=schriften["label"], padding=(6, 6))
    stil.map("Treeview", background=[("selected", ACCENT_LO)],
             foreground=[("selected", "#ffffff")])
    stil.map("Treeview.Heading", background=[("active", BORDER)])

    stil.configure("Vertical.TScrollbar", background=SURFACE2, troughcolor=SURFACE,
                   bordercolor=SURFACE, arrowcolor=MUTED, borderwidth=0)
    stil.configure("TSeparator", background=BORDER)

    return schriften
