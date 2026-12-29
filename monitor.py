"""Device-independent logic: DDC retries, monitor names, configuration, presets."""
import copy
import json
import time

VERSUCHE = 5

STANDARD_KONFIGURATION = {
    "lg": {
        "programm_dir": r"C:\Program Files\LGTV Companion",
        "geraet": "Device1",
        "ip": "",
    },
    # PnP ids (e.g. "ABC0001") that get no DDC tab, for screens without DDC/CI
    "ddc_ausblenden": [],
}


def lies(bildschirm, code, pause=time.sleep):
    """(current, maximum) of a VCP code, or None if the monitor stays silent."""
    for versuch in range(VERSUCHE):
        if versuch:
            pause(0.3)
        antwort = bildschirm.get(code)
        if antwort is not None:
            return antwort
    return None


def schreibe(bildschirm, code, wert, pause=time.sleep):
    """Write a VCP value; True only when reading it back shows the new value."""
    for _ in range(VERSUCHE):
        pause(0.3)
        if not bildschirm.set(code, wert):
            continue
        pause(0.3)
        ist = lies(bildschirm, code, pause)
        if ist is not None and ist[0] == wert:
            return True
    return False


def edid_name(edid):
    """Model name from the 0xFC descriptor of an EDID block."""
    for anfang in (54, 72, 90, 108):
        block = edid[anfang:anfang + 18]
        if len(block) == 18 and block[:4] == b"\x00\x00\x00\xfc":
            return block[5:].split(b"\n")[0].decode("ascii", "replace").strip() or None
    return None


def lade_konfiguration(pfad):
    """Defaults overlaid with the local config file, if there is one."""
    konfiguration = copy.deepcopy(STANDARD_KONFIGURATION)
    try:
        with open(pfad, "r", encoding="utf-8") as f:
            eigene = json.load(f)
    except FileNotFoundError:
        return konfiguration
    konfiguration["lg"].update(eigene.get("lg", {}))
    konfiguration["ddc_ausblenden"] = eigene.get("ddc_ausblenden", [])
    return konfiguration


def teile_preset(preset):
    """Split a preset into TV settings and the DDC part under "_ddc"."""
    lg = dict(preset)
    ddc = lg.pop("_ddc", {})
    return lg, ddc


def werte_fuer(ddc, kennung):
    """{vcp code: value} for one monitor; "*" applies to any monitor without an own entry."""
    eintrag = ddc.get(kennung, ddc.get("*", {}))
    return {int(code): int(wert) for code, wert in eintrag.items()}
