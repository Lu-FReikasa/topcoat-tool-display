# Monitor-Steuerung

Ein Fenster für die Bildschirme an einem Windows-PC: ein LG-Fernseher über LGTV Companion,
alle anderen über DDC/CI (das Display-Kabel).

## Starten

`Monitore starten.vbs` (ohne Konsolenfenster) oder `python app.py`. Voraussetzungen: Windows, Python mit
Tkinter und ein installiertes, mit dem Fernseher gekoppeltes LGTV Companion.

## Einrichten

`config.example.json` nach `config.json` kopieren. `config.json` und `presets.json` bleiben lokal.

- `lg.geraet`, `lg.ip`: Gerät in LGTV Companion und Adresse des Fernsehers.
- `ddc_ausblenden`: PnP-Kennungen von Bildschirmen ohne DDC/CI (zum Beispiel der Fernseher selbst).

## Verhalten

- DDC-Befehle gehen manchmal verloren. Jeder Schreibbefehl wird wiederholt und zurückgelesen.
  Antwortet ein Bildschirm nicht, steht das im Reiter, und es wird erneut versucht.
- Eingang und Stromzustand werden absichtlich nicht angeboten (Gefahr eines schwarzen Bildes).
- Voreinstellungen gelten für alle Bildschirme zugleich.
- LG: Geschrieben wird nur mit `LGTV Companion.exe`, gelesen nur mit `LGTVcli.exe`. `LGTVcli.exe`
  beendet sich nach dem Schreiben nie und blockiert dann Verbindungen zum Fernseher. Wird ein Wert
  „nicht bestätigt“, den Fernseher stromlos neu starten.

## Tests

`python -m unittest`

## Lizenz

AGPL-3.0, siehe `LICENSE`.
