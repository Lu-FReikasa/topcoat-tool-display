"""DDC/CI over the display cable (Windows, dxva2). One command at a time."""
import ctypes as C
import threading
import winreg
from ctypes import wintypes as W

import monitor

_user32 = C.WinDLL("user32")
_dxva2 = C.WinDLL("dxva2")
_sperre = threading.Lock()


class _Physisch(C.Structure):
    _fields_ = [("handle", W.HANDLE), ("text", W.WCHAR * 128)]


class _MonitorInfo(C.Structure):
    _fields_ = [("cbSize", W.DWORD), ("rcMonitor", W.RECT), ("rcWork", W.RECT),
                ("dwFlags", W.DWORD), ("szDevice", W.WCHAR * 32)]


class _Geraet(C.Structure):
    _fields_ = [("cb", W.DWORD), ("DeviceName", W.WCHAR * 32), ("DeviceString", W.WCHAR * 128),
                ("StateFlags", W.DWORD), ("DeviceID", W.WCHAR * 128), ("DeviceKey", W.WCHAR * 128)]


_PROC = C.WINFUNCTYPE(W.BOOL, W.HMONITOR, W.HDC, C.POINTER(W.RECT), W.LPARAM)
_user32.EnumDisplayMonitors.argtypes = [W.HDC, C.POINTER(W.RECT), _PROC, W.LPARAM]
_user32.GetMonitorInfoW.argtypes = [W.HMONITOR, C.POINTER(_MonitorInfo)]
_user32.EnumDisplayDevicesW.argtypes = [W.LPCWSTR, W.DWORD, C.POINTER(_Geraet), W.DWORD]
_dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR.argtypes = [W.HMONITOR, C.POINTER(W.DWORD)]
_dxva2.GetPhysicalMonitorsFromHMONITOR.argtypes = [W.HMONITOR, W.DWORD, C.POINTER(_Physisch)]
_dxva2.GetVCPFeatureAndVCPFeatureReply.argtypes = [
    W.HANDLE, W.BYTE, C.c_void_p, C.POINTER(W.DWORD), C.POINTER(W.DWORD)]
_dxva2.SetVCPFeature.argtypes = [W.HANDLE, W.BYTE, W.DWORD]
_dxva2.DestroyPhysicalMonitor.argtypes = [W.HANDLE]


def _anzeigen():
    """(HMONITOR, GDI device name) of every active screen."""
    gefunden = []

    def merke(hm, _hdc, _rect, _param):
        info = _MonitorInfo()
        info.cbSize = C.sizeof(info)
        if _user32.GetMonitorInfoW(hm, C.byref(info)):
            gefunden.append((hm, info.szDevice))
        return True

    _user32.EnumDisplayMonitors(None, None, _PROC(merke), 0)
    return gefunden


def _kennung(geraetename):
    g = _Geraet()
    g.cb = C.sizeof(g)
    if _user32.EnumDisplayDevicesW(geraetename, 0, C.byref(g), 0):
        teile = g.DeviceID.split("\\")
        if len(teile) > 1:
            return teile[1]
    return None


def _modellname(kennung):
    pfad = "SYSTEM\\CurrentControlSet\\Enum\\DISPLAY\\" + kennung
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, pfad) as k:
            for i in range(winreg.QueryInfoKey(k)[0]):
                try:
                    with winreg.OpenKey(k, winreg.EnumKey(k, i) + "\\Device Parameters") as p:
                        name = monitor.edid_name(winreg.QueryValueEx(p, "EDID")[0])
                except OSError:
                    continue
                if name:
                    return name
    except OSError:
        pass
    return kennung


def liste():
    """[(pnp id, model name)] of the connected screens."""
    ergebnis = []
    for _hm, geraet in _anzeigen():
        kennung = _kennung(geraet)
        if kennung:
            ergebnis.append((kennung, _modellname(kennung)))
    return ergebnis


class Bildschirm:
    """One screen, found again by its id on every command (survives sleep and replugging)."""

    def __init__(self, kennung):
        self.kennung = kennung

    def _mit_handle(self, aktion):
        with _sperre:
            for hm, geraet in _anzeigen():
                if _kennung(geraet) != self.kennung:
                    continue
                anzahl = W.DWORD()
                if not _dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR(hm, C.byref(anzahl)):
                    return None
                feld = (_Physisch * anzahl.value)()
                if not _dxva2.GetPhysicalMonitorsFromHMONITOR(hm, anzahl.value, feld):
                    return None
                try:
                    return aktion(feld[0].handle)
                finally:
                    for p in feld:
                        _dxva2.DestroyPhysicalMonitor(p.handle)
        return None

    def get(self, code):
        def lesen(handle):
            ist, maximum = W.DWORD(), W.DWORD()
            if _dxva2.GetVCPFeatureAndVCPFeatureReply(handle, code, None,
                                                      C.byref(ist), C.byref(maximum)):
                return ist.value, maximum.value
            return None
        return self._mit_handle(lesen)

    def set(self, code, wert):
        return bool(self._mit_handle(lambda h: _dxva2.SetVCPFeature(h, code, wert)))
