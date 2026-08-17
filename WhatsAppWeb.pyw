#!/usr/bin/env python3
from __future__ import annotations

import argparse
import base64
import ctypes
import datetime as dt
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import traceback
import uuid
from typing import Any

APP_NAME = "WhatsApp Web Portable"
APP_ID = "twofish1337.whatsappwebportable"
WHATSAPP_URL = "https://web.whatsapp.com/"
WHATSAPP_ORIGIN = "https://web.whatsapp.com"
MUTEX_NAME = r"Local\twofish1337_whatsapp_web_portable_single_instance"
VERSION = "5.5"
FROZEN = bool(getattr(sys, "frozen", False))

# WA_PORTABLE_ROOT wird vom gebauten EXE-Bootstrap gesetzt. Dadurch bleiben
# Profil, Runtime und Konfiguration immer neben der EXE und nicht im Temp-Ordner.
_default_root = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent
ROOT = Path(os.environ.get("WA_PORTABLE_ROOT", str(_default_root))).resolve()
DATA = ROOT / "data"
PROFILE = DATA / "profile"
CONFIG = DATA / "config.json"
STATE = DATA / "state.json"
LOG = DATA / "runtime.log"
BROWSERS = ROOT / "runtime" / "playwright-browsers"
ICON = ROOT / "assets" / "whatsapp_web_py.ico"
SHORTCUT = ROOT / f"{APP_NAME}.lnk"
SCRIPT = Path(os.environ.get("WA_APP_SCRIPT", str(ROOT / "WhatsAppWeb.pyw"))).resolve()
SETUP_BAT = ROOT / "Setup.bat"
FEATURES_BAT = ROOT / "Features.bat"
VENV = ROOT / ".venv"
VENV_PYTHON = VENV / "Scripts" / "python.exe"
VENV_PYTHONW = VENV / "Scripts" / "pythonw.exe"
LAUNCHER_EXE = ROOT / "WhatsAppWebPortable.exe"

os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(BROWSERS)

DEFAULT_CONFIG: dict[str, Any] = {
    "theme": "dark",
    "microphone_enabled": True,
    "auto_runtime_update": True,
    "runtime_update_days": 7,
    "window_width": 1200,
    "window_height": 900,
    "last_save_directory": "",
}


def set_process_app_user_model_id() -> bool:
    """Give launcher/Python wrapper the same stable Windows taskbar identity."""
    if os.name != "nt":
        return False
    try:
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        fn = shell32.SetCurrentProcessExplicitAppUserModelID
        fn.argtypes = [ctypes.c_wchar_p]
        fn.restype = ctypes.c_int32
        return int(fn(APP_ID)) >= 0
    except Exception:
        return False


# Must happen before any UI is created. The Chromium child window receives the
# same ID separately once its HWND exists.
_PROCESS_APP_ID_SET = set_process_app_user_model_id()


def win_hidden_kwargs() -> dict[str, Any]:
    if os.name != "nt":
        return {}
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 0
    return {"startupinfo": si, "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}


def message(text: str, *, error: bool = False) -> None:
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, text, APP_NAME, 0x10 if error else 0x40)
            return
        except Exception:
            pass
    stream = sys.stderr if error else sys.stdout
    try:
        stream.write(text + "\n")
    except Exception:
        pass


def log(text: str) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    line = f"[{dt.datetime.now().isoformat(timespec='seconds')}] {text}\n"
    try:
        with LOG.open("a", encoding="utf-8") as f:
            f.write(line)
    except OSError:
        pass


def read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    tmp.replace(path)


def read_config() -> dict[str, Any]:
    cfg = DEFAULT_CONFIG.copy()
    cfg.update({k: v for k, v in read_json(CONFIG).items() if k in DEFAULT_CONFIG})
    if cfg["theme"] not in {"dark", "light", "system"}:
        cfg["theme"] = "dark"
    cfg["microphone_enabled"] = bool(cfg["microphone_enabled"])
    cfg["auto_runtime_update"] = bool(cfg["auto_runtime_update"])
    try:
        cfg["runtime_update_days"] = max(1, min(90, int(cfg["runtime_update_days"])))
        cfg["window_width"] = max(800, min(3840, int(cfg["window_width"])))
        cfg["window_height"] = max(600, min(2160, int(cfg["window_height"])))
    except (TypeError, ValueError):
        cfg.update({k: DEFAULT_CONFIG[k] for k in ("runtime_update_days", "window_width", "window_height")})
    if not CONFIG.exists():
        write_json(CONFIG, cfg)
    return cfg


def save_config(cfg: dict[str, Any]) -> None:
    clean = DEFAULT_CONFIG.copy()
    clean.update({k: v for k, v in cfg.items() if k in DEFAULT_CONFIG})
    write_json(CONFIG, clean)


def run(command: list[str], *, timeout: int = 1200, env: dict[str, str] | None = None) -> tuple[int, str]:
    merged = os.environ.copy()
    if env:
        merged.update(env)
    try:
        p = subprocess.run(
            command,
            cwd=str(ROOT),
            env=merged,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=timeout,
            check=False,
            **win_hidden_kwargs(),
        )
        return p.returncode, p.stdout or ""
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)


def runtime_python() -> Path:
    return VENV_PYTHON if VENV_PYTHON.exists() else Path(sys.executable)


def ensure_venv(*, show_result: bool = True) -> int:
    if VENV_PYTHON.exists() and VENV_PYTHONW.exists():
        return 0
    DATA.mkdir(parents=True, exist_ok=True)
    candidates: list[list[str]] = []
    if not FROZEN:
        candidates.append([sys.executable, "-m", "venv", str(VENV)])
    py = shutil.which("py")
    if py:
        candidates.append([py, "-3", "-m", "venv", str(VENV)])
    python = shutil.which("python")
    if python and Path(python).resolve() != Path(sys.executable).resolve():
        candidates.append([python, "-m", "venv", str(VENV)])
    last = "Kein Python-Interpreter gefunden."
    for command in candidates:
        code, out = run(command, timeout=600)
        if code == 0 and VENV_PYTHON.exists():
            log("Lokale Python-Umgebung erstellt.")
            return 0
        last = out[-3000:] or f"Exitcode {code}: {' '.join(command)}"
    log("Venv-Erstellung fehlgeschlagen: " + last)
    if show_result:
        message("Die lokale Python-Umgebung .venv konnte nicht erstellt werden.\n\nSiehe data\\runtime.log", error=True)
    return 1


def setup_project(*, show_result: bool = True) -> int:
    log("Setup gestartet.")
    if ensure_venv(show_result=show_result) != 0:
        return 1
    if update_runtime(show_result=False) != 0:
        if show_result:
            message("Setup: Playwright/Chromium konnten nicht eingerichtet werden.\n\nSiehe data\\runtime.log", error=True)
        return 1
    cfg = read_config()
    cfg["theme"] = "dark"
    cfg["microphone_enabled"] = True
    save_config(cfg)
    # Das normale Setup verlinkt bewusst die aktuelle .pyw-Version und nicht
    # versehentlich eine eventuell noch herumliegende ältere EXE.
    if create_shortcut(show_result=False, prefer_exe=False) != 0:
        if show_result:
            message("Setup abgeschlossen, aber der Shortcut konnte nicht erstellt werden.\n\nSiehe data\\runtime.log", error=True)
        return 1
    log("Setup abgeschlossen.")
    if show_result:
        message("Setup abgeschlossen: Runtime aktuell, Darkmode aktiv, Mikrofon aktiv sowie Shortcut/Taskleisten-ID eingerichtet.")
    return 0


def update_runtime(*, show_result: bool = True) -> int:
    DATA.mkdir(parents=True, exist_ok=True)
    BROWSERS.mkdir(parents=True, exist_ok=True)
    python = str(runtime_python())
    code, out = run([python, "-m", "pip", "install", "--disable-pip-version-check", "--upgrade", "playwright"], timeout=1200)
    if code != 0:
        log("Runtime-Update pip fehlgeschlagen: " + out[-3000:])
        if show_result:
            message("Playwright konnte nicht installiert/aktualisiert werden.\n\nSiehe data\\runtime.log", error=True)
        return 1
    code, out = run([python, "-m", "playwright", "install", "chromium"], timeout=1800)
    if code != 0:
        log("Runtime-Update Chromium fehlgeschlagen: " + out[-3000:])
        if show_result:
            message("Chromium konnte nicht installiert/aktualisiert werden.\n\nSiehe data\\runtime.log", error=True)
        return 1
    state = read_json(STATE)
    state["last_runtime_update"] = dt.date.today().isoformat()
    write_json(STATE, state)
    log("Runtime aktualisiert.")
    if show_result:
        message("Playwright und portables Chromium sind aktuell.")
    return 0


def runtime_update_due(cfg: dict[str, Any]) -> bool:
    if not cfg.get("auto_runtime_update", True):
        return False
    raw = read_json(STATE).get("last_runtime_update")
    if not raw:
        return True
    try:
        last = dt.date.fromisoformat(str(raw))
        return (dt.date.today() - last).days >= int(cfg["runtime_update_days"])
    except (ValueError, TypeError):
        return True


def set_theme(theme: str, *, show_result: bool = True) -> int:
    cfg = read_config()
    cfg["theme"] = theme
    save_config(cfg)
    if show_result:
        message(f"Theme: {theme}. Gilt ab dem nächsten Start.")
    return 0


def set_microphone(enabled: bool, *, show_result: bool = True) -> int:
    cfg = read_config()
    cfg["microphone_enabled"] = enabled
    save_config(cfg)
    if show_result:
        message("Mikrofon für Sprachnachrichten/Audioanrufe: " + ("AN" if enabled else "AUS") + ".\nKamera bleibt nicht freigegeben.")
    return 0


# --- Windows taskbar identity -------------------------------------------------
# Sicherheitsprinzip v5.5:
# - Niemals Dateien im Windows-Ordner "User Pinned\\TaskBar" enumerieren,
#   überschreiben oder über deren PropertyStore verändern.
# - Die feste AppUserModelID wird ausschließlich auf unserer eigenen .lnk und
#   auf die tatsächlich zu WhatsApp gehörenden Chromium-HWNDs gesetzt.
# Microsoft empfiehlt bei vorhandenem Shortcut die AppUserModelID direkt auf
# diesem Shortcut; Relaunch*-Fensterproperties sind dann nicht erforderlich.
_TASKBAR_IDENTITY_MARKED_HANDLES: set[int] = set()
_LOADED_ICON_HANDLES: list[int] = []


def _win_guid(guid_text: str) -> Any:
    GUID = getattr(_win_guid, "_GUID", None)
    if GUID is None:
        class GUID(ctypes.Structure):  # type: ignore[no-redef]
            _fields_ = [
                ("Data1", ctypes.c_ulong),
                ("Data2", ctypes.c_ushort),
                ("Data3", ctypes.c_ushort),
                ("Data4", ctypes.c_ubyte * 8),
            ]
        setattr(_win_guid, "_GUID", GUID)
    value = uuid.UUID(guid_text)
    return GUID(
        value.time_low,
        value.time_mid,
        value.time_hi_version,
        (ctypes.c_ubyte * 8).from_buffer_copy(value.bytes[8:]),
    )


def _set_windows_property_store_strings(store_ptr: Any, values: list[tuple[Any, str]]) -> bool:
    HRESULT = ctypes.c_long
    VT_LPWSTR = 31

    class PROPVARIANT_UNION(ctypes.Union):
        _fields_ = [("pwszVal", ctypes.c_wchar_p), ("_padding", ctypes.c_ulonglong)]

    class PROPVARIANT(ctypes.Structure):
        _anonymous_ = ("value",)
        _fields_ = [
            ("vt", ctypes.c_ushort),
            ("wReserved1", ctypes.c_ushort),
            ("wReserved2", ctypes.c_ushort),
            ("wReserved3", ctypes.c_ushort),
            ("value", PROPVARIANT_UNION),
        ]

    class IPropertyStoreVtbl(ctypes.Structure):
        pass

    class IPropertyStore(ctypes.Structure):
        pass

    IPropertyStoreVtbl._fields_ = [
        ("QueryInterface", ctypes.c_void_p),
        ("AddRef", ctypes.c_void_p),
        ("Release", ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)),
        ("GetCount", ctypes.c_void_p),
        ("GetAt", ctypes.c_void_p),
        ("GetValue", ctypes.c_void_p),
        ("SetValue", ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)),
        ("Commit", ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p)),
    ]
    IPropertyStore._fields_ = [("lpVtbl", ctypes.POINTER(IPropertyStoreVtbl))]

    store = ctypes.cast(store_ptr, ctypes.POINTER(IPropertyStore))
    buffers: list[Any] = []
    ok = True
    try:
        for key, text in values:
            buffer = ctypes.create_unicode_buffer(str(text))
            buffers.append(buffer)
            pv = PROPVARIANT()
            pv.vt = VT_LPWSTR
            pv.pwszVal = ctypes.cast(buffer, ctypes.c_wchar_p)
            if store.contents.lpVtbl.contents.SetValue(store_ptr, ctypes.byref(key), ctypes.byref(pv)) < 0:
                ok = False
        if store.contents.lpVtbl.contents.Commit(store_ptr) < 0:
            ok = False
    finally:
        try:
            store.contents.lpVtbl.contents.Release(store_ptr)
        except Exception:
            pass
    return ok


def _app_id_property_values() -> list[tuple[Any, str]]:
    if os.name != "nt":
        return []

    class PROPERTYKEY(ctypes.Structure):
        _fields_ = [
            ("fmtid", type(_win_guid("00000000-0000-0000-0000-000000000000"))),
            ("pid", ctypes.c_ulong),
        ]

    app_model_fmtid = _win_guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3")
    return [(PROPERTYKEY(app_model_fmtid, 5), APP_ID)]


def set_window_taskbar_properties(hwnd: int) -> bool:
    if os.name != "nt" or not hwnd:
        return False
    initialized = False
    try:
        from ctypes import wintypes
        values = _app_id_property_values()
        iid_property_store = _win_guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99")
        hr_init = int(ctypes.windll.ole32.CoInitialize(None))
        initialized = hr_init >= 0
        store_ptr = ctypes.c_void_p()
        shell32 = ctypes.windll.shell32
        shell32.SHGetPropertyStoreForWindow.argtypes = [
            wintypes.HWND,
            ctypes.POINTER(type(iid_property_store)),
            ctypes.POINTER(ctypes.c_void_p),
        ]
        shell32.SHGetPropertyStoreForWindow.restype = ctypes.c_long
        hr = shell32.SHGetPropertyStoreForWindow(
            wintypes.HWND(hwnd), ctypes.byref(iid_property_store), ctypes.byref(store_ptr)
        )
        if hr < 0 or not store_ptr.value:
            return False
        return _set_windows_property_store_strings(store_ptr, values)
    except Exception as exc:
        log(f"Taskleisten-ID: Fenster {hwnd} konnte nicht markiert werden: {exc}")
        return False
    finally:
        if initialized:
            try:
                ctypes.windll.ole32.CoUninitialize()
            except Exception:
                pass


def set_shortcut_taskbar_properties(shortcut_path: Path) -> bool:
    """Setzt nur die AUMID auf unserer eigenen .lnk; keine Pinned-Ordner."""
    if os.name != "nt" or not shortcut_path.exists():
        return False
    initialized = False
    try:
        values = _app_id_property_values()
        iid_property_store = _win_guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99")
        hr_init = int(ctypes.windll.ole32.CoInitialize(None))
        initialized = hr_init >= 0
        store_ptr = ctypes.c_void_p()
        shell32 = ctypes.windll.shell32
        shell32.SHGetPropertyStoreFromParsingName.argtypes = [
            ctypes.c_wchar_p,
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.POINTER(type(iid_property_store)),
            ctypes.POINTER(ctypes.c_void_p),
        ]
        shell32.SHGetPropertyStoreFromParsingName.restype = ctypes.c_long
        GPS_READWRITE = 0x00000002
        hr = shell32.SHGetPropertyStoreFromParsingName(
            str(shortcut_path), None, GPS_READWRITE,
            ctypes.byref(iid_property_store), ctypes.byref(store_ptr),
        )
        if hr < 0 or not store_ptr.value:
            log(f"Taskleisten-ID: PropertyStore nicht verfügbar für {shortcut_path} (HRESULT {hr}).")
            return False
        return _set_windows_property_store_strings(store_ptr, values)
    except Exception as exc:
        log(f"Taskleisten-ID: Eigener Shortcut konnte nicht markiert werden: {shortcut_path}: {exc}")
        return False
    finally:
        if initialized:
            try:
                ctypes.windll.ole32.CoUninitialize()
            except Exception:
                pass


def sync_own_shortcut_identity(*, show_result: bool = False) -> bool:
    """Aktualisiert ausschließlich WhatsApp Web Portable.lnk im Projektordner."""
    if os.name != "nt" or not SHORTCUT.exists():
        return False
    ok = set_shortcut_taskbar_properties(SHORTCUT)
    log(f"Eigene Shortcut-Identität: AppID={APP_ID}; gesetzt={ok}; Pfad={SHORTCUT}")
    if show_result:
        if ok:
            message("AppUserModelID der eigenen Verknüpfung wurde aktualisiert.")
        else:
            message("AppUserModelID der eigenen Verknüpfung konnte nicht gesetzt werden.\n\nSiehe data\\runtime.log", error=True)
    return ok


def set_window_icon(hwnd: int) -> bool:
    if os.name != "nt" or not hwnd or not ICON.exists():
        return False
    try:
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        IMAGE_ICON = 1
        LR_LOADFROMFILE = 0x00000010
        WM_SETICON = 0x0080
        ICON_SMALL = 0
        ICON_BIG = 1
        user32.LoadImageW.argtypes = [
            wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
            ctypes.c_int, ctypes.c_int, wintypes.UINT,
        ]
        user32.LoadImageW.restype = wintypes.HANDLE
        big_icon = user32.LoadImageW(None, str(ICON), IMAGE_ICON, 32, 32, LR_LOADFROMFILE)
        small_icon = user32.LoadImageW(None, str(ICON), IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
        if big_icon:
            _LOADED_ICON_HANDLES.append(int(big_icon))
            user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, big_icon)
        if small_icon:
            _LOADED_ICON_HANDLES.append(int(small_icon))
            user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, small_icon)
        return bool(big_icon or small_icon)
    except Exception as exc:
        log(f"Taskleisten-ID: Icon für Fenster {hwnd} konnte nicht gesetzt werden: {exc}")
        return False


def sync_chromium_taskbar_windows(pids: set[int], tagged: set[int]) -> int:
    if os.name != "nt" or not pids:
        return 0
    changed = 0
    for hwnd in visible_window_handles(pids):
        if hwnd in tagged:
            continue
        icon_ok = set_window_icon(hwnd)
        props_ok = set_window_taskbar_properties(hwnd)
        if icon_ok or props_ok:
            tagged.add(hwnd)
            _TASKBAR_IDENTITY_MARKED_HANDLES.add(hwnd)
            changed += 1
    if changed:
        log(f"Taskleisten-ID: {changed} Chromium-Fenster mit AppID/Icon markiert.")
    return changed


def create_shortcut(*, show_result: bool = True, prefer_exe: bool = True) -> int:
    if os.name != "nt":
        return 1
    forced_target = os.environ.get("WA_SHORTCUT_TARGET", "").strip()
    launcher = Path(forced_target).resolve() if forced_target else LAUNCHER_EXE
    if (forced_target or prefer_exe) and launcher.exists():
        target = launcher
        arguments = ""
    else:
        target = VENV_PYTHONW if VENV_PYTHONW.exists() else Path(sys.executable).with_name("pythonw.exe")
        if not target.exists():
            target = Path(sys.executable)
        arguments = f'"{SCRIPT}"'
    shortcut_icon = ICON if ICON.exists() else target
    env = {
        "WA_SHORTCUT": str(SHORTCUT),
        "WA_TARGET": str(target),
        "WA_ARGUMENTS": arguments,
        "WA_WORKDIR": str(ROOT),
        "WA_ICON": str(shortcut_icon),
    }
    ps = r"""
$ErrorActionPreference='Stop'
$w = New-Object -ComObject WScript.Shell
$s = $w.CreateShortcut($env:WA_SHORTCUT)
$s.TargetPath = $env:WA_TARGET
$s.Arguments = $env:WA_ARGUMENTS
$s.WorkingDirectory = $env:WA_WORKDIR
$s.WindowStyle = 1
$s.Description = 'WhatsApp Web Portable'
if (Test-Path $env:WA_ICON) { $s.IconLocation = $env:WA_ICON + ',0' }
$s.Save()
"""
    code, out = run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", ps], timeout=60, env=env)
    if code != 0:
        log("Shortcut fehlgeschlagen: " + out[-2000:])
        if show_result:
            message("Shortcut konnte nicht erstellt werden.\n\nSiehe data\\runtime.log", error=True)
        return 1

    identity_ok = sync_own_shortcut_identity(show_result=False)
    log(f"Shortcut erstellt: {SHORTCUT}; Ziel={target}; AppID gesetzt={identity_ok}.")
    if show_result:
        suffix = "" if identity_ok else "\nHinweis: AppUserModelID konnte nicht gesetzt werden; siehe runtime.log."
        message(f"Shortcut erstellt:\n{SHORTCUT}{suffix}")
    return 0

def powershell_pids(filter_script: str) -> list[int]:
    code, out = run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", filter_script], timeout=30)
    if code != 0:
        return []
    return sorted({int(x.strip()) for x in out.splitlines() if x.strip().isdigit()})


def quote_ps(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def own_chromium_pids() -> list[int]:
    if os.name != "nt":
        return []
    profile = quote_ps(str(PROFILE))
    return powershell_pids(
        f"$p={profile}; $c=[StringComparison]::OrdinalIgnoreCase; "
        "Get-CimInstance Win32_Process | ? { $_.CommandLine -and ($_.Name -ieq 'chrome.exe' -or $_.Name -ieq 'chromium.exe') -and $_.CommandLine.IndexOf($p,$c) -ge 0 } | % { $_.ProcessId }"
    )


def stale_runtime_pids() -> list[int]:
    if os.name != "nt":
        return []
    root = quote_ps(str(ROOT))
    self_pid = os.getpid()
    return powershell_pids(
        f"$r={root}; $self={self_pid}; $c=[StringComparison]::OrdinalIgnoreCase; "
        "Get-CimInstance Win32_Process | ? { $_.CommandLine -and $_.ProcessId -ne $self -and "
        "(($_.Name -ieq 'node.exe' -and $_.CommandLine.IndexOf('playwright',$c) -ge 0) -or "
        "(($_.Name -ieq 'python.exe' -or $_.Name -ieq 'pythonw.exe') -and $_.CommandLine.IndexOf('WhatsAppWeb.pyw',$c) -ge 0)) -and "
        "$_.CommandLine.IndexOf($r,$c) -ge 0 } | % { $_.ProcessId }"
    )


def kill_pids(pids: list[int]) -> None:
    pids = sorted({p for p in pids if p > 0 and p != os.getpid()})
    if not pids or os.name != "nt":
        return
    cmd = ["taskkill", "/F", "/T"]
    for pid in pids:
        cmd += ["/PID", str(pid)]
    run(cmd, timeout=30)


def remove_profile_locks() -> None:
    for name in ("SingletonLock", "SingletonCookie", "SingletonSocket"):
        p = PROFILE / name
        try:
            if p.is_dir():
                shutil.rmtree(p)
            elif p.exists() or p.is_symlink():
                p.unlink()
        except OSError:
            pass


def repair_runtime(*, include_wrappers: bool = True, show_result: bool = True) -> int:
    kill_pids(own_chromium_pids())
    if include_wrappers:
        kill_pids(stale_runtime_pids())
    remove_profile_locks()
    if show_result:
        message("Eigene hängende Chromium/Playwright-Prozesse und Profil-Locks wurden bereinigt.")
    return 0


def visible_window_handles(pids: set[int]) -> list[int]:
    if os.name != "nt" or not pids:
        return []
    try:
        import ctypes
        from ctypes import wintypes
        result: list[int] = []
        proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user32 = ctypes.windll.user32
        def cb(hwnd: int, _lp: int) -> bool:
            if user32.IsWindowVisible(hwnd):
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if int(pid.value) in pids:
                    result.append(int(hwnd))
            return True
        user32.EnumWindows(proc(cb), 0)
        return result
    except Exception:
        return []


def focus_existing() -> bool:
    handles = visible_window_handles(set(own_chromium_pids()))
    if not handles:
        return False
    try:
        import ctypes
        user32 = ctypes.windll.user32
        user32.ShowWindow(handles[0], 9)
        user32.SetForegroundWindow(handles[0])
        return True
    except Exception:
        return False


class SingleInstance:
    def __init__(self) -> None:
        self.handle = None
        self.already_running = False
        if os.name == "nt":
            try:
                import ctypes
                self.handle = ctypes.windll.kernel32.CreateMutexW(None, False, MUTEX_NAME)
                self.already_running = ctypes.windll.kernel32.GetLastError() == 183
            except Exception:
                pass
    def close(self) -> None:
        if os.name == "nt" and self.handle:
            try:
                import ctypes
                ctypes.windll.kernel32.CloseHandle(self.handle)
            except Exception:
                pass
            self.handle = None


def windows_dark() -> bool:
    if os.name != "nt":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        return int(value) == 0
    except Exception:
        return False


def color_scheme(cfg: dict[str, Any]) -> str:
    if cfg["theme"] in {"dark", "light"}:
        return str(cfg["theme"])
    return "dark" if windows_dark() else "light"


def safe_filename(name: str) -> str:
    raw = str(name or "WhatsApp_Datei").strip()
    name = re.split(r"[\\/]", raw)[-1].strip() or "WhatsApp_Datei"
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(". ") or "WhatsApp_Datei"


def save_dialog(suggested: str, cfg: dict[str, Any]) -> Path | None:
    if os.name != "nt":
        return None
    env = {
        "WA_FILENAME": safe_filename(suggested),
        "WA_INITIALDIR": str(cfg.get("last_save_directory", "") or ""),
    }
    ps = r"""
Add-Type -AssemblyName System.Windows.Forms
$d = New-Object System.Windows.Forms.SaveFileDialog
$d.Title = 'WhatsApp-Datei speichern unter'
$d.FileName = $env:WA_FILENAME
$d.Filter = 'Alle Dateien (*.*)|*.*'
$d.OverwritePrompt = $true
$d.RestoreDirectory = $true
if ($env:WA_INITIALDIR -and (Test-Path $env:WA_INITIALDIR -PathType Container)) {
  $d.InitialDirectory = $env:WA_INITIALDIR
} else {
  $d.InitialDirectory = [Environment]::GetFolderPath('Desktop')
}
$f = New-Object System.Windows.Forms.Form
$f.TopMost = $true
$f.ShowInTaskbar = $false
$f.StartPosition = 'Manual'
$f.Location = New-Object System.Drawing.Point(-32000,-32000)
$f.Size = New-Object System.Drawing.Size(1,1)
$f.Show()
try {
  if ($d.ShowDialog($f) -eq [System.Windows.Forms.DialogResult]::OK) {
    [Console]::Write([Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($d.FileName)))
  }
} finally { $f.Close(); $f.Dispose(); $d.Dispose() }
"""
    code, out = run(["powershell", "-STA", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", ps], timeout=600, env=env)
    if code != 0:
        log("Speichern-unter-Dialog fehlgeschlagen: " + out[-2000:])
        message("Der Windows-Dialog 'Speichern unter' konnte nicht geöffnet werden.\n\nSiehe data\\runtime.log", error=True)
        return None
    selected = out.strip()
    if not selected:
        return None
    try:
        target = Path(base64.b64decode(selected).decode("utf-8"))
    except Exception as exc:
        log(f"Speichern-unter-Pfad konnte nicht dekodiert werden: {exc}")
        return None
    cfg["last_save_directory"] = str(target.parent)
    save_config(cfg)
    return target


def handle_download(download: Any) -> None:
    cfg = read_config()
    target = save_dialog(str(download.suggested_filename), cfg)
    if target is None:
        try:
            download.cancel()
        except Exception:
            pass
        return
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        download.save_as(str(target))
        log(f"Download gespeichert: {target}")
    except Exception as exc:
        log(f"Download save_as fehlgeschlagen: {exc}")
        message(f"Download konnte nicht gespeichert werden:\n{target}\n\n{exc}", error=True)


def is_normal_target_close(exc: BaseException | str) -> bool:
    """Return True for Playwright's normal page/context/browser-close error."""
    text = str(exc).lower().replace("\n", " ")
    return (
        "target page, context or browser has been closed" in text
        or "browser has been closed" in text
        or "context has been closed" in text
        or "page has been closed" in text
    )


def browser_args(cfg: dict[str, Any]) -> list[str]:
    args = [
        f"--app={WHATSAPP_URL}",
        f"--window-size={cfg['window_width']},{cfg['window_height']}",
        "--disable-background-mode",
        "--disable-notifications",
        "--disable-default-apps",
        "--no-default-browser-check",
        "--no-first-run",
        "--password-store=basic",
        "--use-mock-keychain",
    ]
    if color_scheme(cfg) == "dark":
        args.append("--force-dark-mode")
    return args


def launch(*, profile_retry: bool = False, install_retry: bool = False) -> int:
    log(f"App-Start Version {VERSION}; Python={sys.executable}; ROOT={ROOT}")
    log("Startphase 1/5: Konfiguration laden.")
    cfg = read_config()
    if os.name == "nt":
        log(f"Windows-AppID aktiv: {APP_ID}; Prozess-ID gesetzt={_PROCESS_APP_ID_SET}.")
        if not SHORTCUT.exists():
            log("Eigener Shortcut fehlt; stille Neuerstellung wird versucht.")
            create_shortcut(show_result=False)

    log("Startphase 2/5: Runtime prüfen.")
    if runtime_update_due(cfg):
        code = update_runtime(show_result=False)
        if code != 0:
            # Ein fehlgeschlagenes Komfort-Update darf einen bereits installierten
            # Browser nicht am Start hindern. Der eigentliche Playwright-Start
            # liefert danach ggf. den konkreten Fehler.
            log("Automatisches Runtime-Update fehlgeschlagen; Start wird mit vorhandener Runtime fortgesetzt.")

    log("Startphase 3/5: Playwright importieren.")
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError:
        if install_retry or update_runtime(show_result=False) != 0:
            message("Playwright fehlt und konnte nicht automatisch eingerichtet werden.\nBitte Setup.bat starten.\n\nSiehe data\\runtime.log", error=True)
            return 2
        return launch(profile_retry=profile_retry, install_retry=True)

    PROFILE.mkdir(parents=True, exist_ok=True)
    log(f"Startphase 4/5: Profil bereit: {PROFILE}")

    # Beim normalen Start werden keine Python-/Wrapper-Prozesse mehr per taskkill
    # beendet. Die alte Bereinigung konnte einen gültigen pythonw-Kindprozess als
    # vermeintlich veraltet abschießen. Reparatur geschieht nur noch explizit oder
    # nach einem eindeutig erkannten Chromium-Profil-Lock.
    scheme = color_scheme(cfg)
    pw = None
    context = None
    result = 0
    retry_profile = False
    retry_install = False
    window_started = False
    try:
        log("Startphase 5/5: Playwright starten.")
        pw = sync_playwright().start()
        log(f"Chromium-Profil öffnen: {PROFILE}")
        context = pw.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE),
            headless=False,
            args=browser_args(cfg),
            accept_downloads=True,
            no_viewport=True,
            locale="de-DE",
            color_scheme=scheme,
        )
        context.clear_permissions()
        if cfg.get("microphone_enabled", True):
            # Nur WhatsApp bekommt Mikrofonrecht; Kamera wird absichtlich nicht freigegeben.
            context.grant_permissions(["microphone"], origin=WHATSAPP_ORIGIN)

        guarded: set[int] = set()
        def guard(page: Any) -> None:
            if id(page) in guarded:
                return
            guarded.add(id(page))
            page.on("download", handle_download)
        for p in context.pages:
            guard(p)
        context.on("page", guard)

        page = context.pages[0] if context.pages else context.new_page()
        guard(page)
        if not page.url.startswith(WHATSAPP_URL):
            page.goto(WHATSAPP_URL, wait_until="domcontentloaded", timeout=60000)
        page.bring_to_front()
        window_started = True
        log("WhatsApp-Fenster gestartet.")

        # Chromium ist ein separater Prozess. Daher bekommt sein echtes HWND
        # dieselbe AppUserModelID wie Launcher und Shortcut. Das verhindert das
        # zweite Chromium-Symbol neben dem angehefteten WhatsApp-Icon.
        browser_pids = set(own_chromium_pids())
        tagged_taskbar_windows: set[int] = set()
        for _ in range(20):
            if sync_chromium_taskbar_windows(browser_pids, tagged_taskbar_windows):
                break
            time.sleep(0.10)
        if tagged_taskbar_windows:
            log(f"Taskleisten-ID auf Chromium-Fenster gesetzt: {len(tagged_taskbar_windows)} HWND(s).")
        else:
            log("Hinweis: Chromium-HWND für Taskleisten-ID konnte beim Start noch nicht gesetzt/gefunden werden.")
        next_taskbar_scan = time.monotonic() + 1.0

        # Beim Schließen des letzten Chromium-App-Fensters kann Playwright den
        # gerade laufenden wait_for_timeout()-Aufruf mit einem Target-Closed-
        # Fehler abbrechen. Das ist ein normaler Benutzer-Shutdown, kein Fehler.
        while True:
            try:
                pages = [p for p in context.pages if not p.is_closed()]
                if not pages:
                    break
                if os.name == "nt" and time.monotonic() >= next_taskbar_scan:
                    # Erfasst auch später erzeugte Chromium-Top-Level-Fenster,
                    # z. B. einen separaten Audioanruf-/Popup-Dialog.
                    sync_chromium_taskbar_windows(browser_pids, tagged_taskbar_windows)
                    next_taskbar_scan = time.monotonic() + 1.0
                pages[0].wait_for_timeout(500)
            except PlaywrightError as exc:
                if is_normal_target_close(exc):
                    log("WhatsApp-Fenster geschlossen; regulärer Playwright-Shutdown erkannt.")
                    break
                raise
        log("Alle WhatsApp-Seiten geschlossen; App beendet sich regulär.")
    except PlaywrightError as exc:
        text = str(exc)
        low = text.lower()
        # Schutz gegen denselben Race exakt zwischen zwei API-Aufrufen. Nur nach
        # erfolgreich geöffnetem Fenster wird Target-Closed als Exit 0 gewertet;
        # Startfehler bleiben echte Fehler.
        if window_started and is_normal_target_close(exc):
            log("Playwright-Shutdown nach Fensterschluss als regulärer Exit erkannt.")
            result = 0
        else:
            log("Playwright-Fehler: " + text)
            if not install_retry and ("executable doesn't exist" in low or "playwright install" in low):
                if update_runtime(show_result=False) == 0:
                    retry_install = True
                else:
                    result = 3
            elif not profile_retry and ("singleton" in low or "profile directory" in low or "user data directory" in low):
                log("Profil-Lock erkannt; gezielte Chromium-/Profil-Reparatur vor einmaligem Neustart.")
                repair_runtime(include_wrappers=False, show_result=False)
                retry_profile = True
            else:
                result = 3

            if result == 3:
                message("Playwright-Fehler.\n\n" + text + "\n\nSiehe data\\runtime.log", error=True)
    finally:
        # Erst den aktuellen Playwright-Treiber sauber beenden, dann ggf. neu
        # versuchen. So laufen beim Retry nicht zwei Driver parallel.
        if context is not None:
            try:
                context.close()
            except Exception as exc:
                if not is_normal_target_close(exc):
                    log(f"Context-Close Hinweis: {exc}")
        if pw is not None:
            try:
                pw.stop()
            except Exception as exc:
                log(f"Playwright-Stop Hinweis: {exc}")
        remove_profile_locks()

    if retry_install:
        log("Playwright/Chromium aktualisiert; Start wird einmal wiederholt.")
        return launch(profile_retry=profile_retry, install_retry=True)
    if retry_profile:
        log("Profil-Lock bereinigt; Start wird einmal wiederholt.")
        return launch(profile_retry=True, install_retry=install_retry)
    return result


def reset_profile() -> int:
    repair_runtime(include_wrappers=True, show_result=False)
    if PROFILE.exists():
        shutil.rmtree(PROFILE, ignore_errors=True)
    message("WhatsApp-Profil/Login wurde gelöscht.")
    return 0


def build_launcher_exe() -> int:
    if os.name != "nt":
        message("Die Windows-EXE kann nur unter Windows gebaut werden.", error=True)
        return 1
    if ensure_venv(show_result=True) != 0:
        return 1
    python = str(runtime_python())
    code, out = run([python, "-m", "pip", "install", "--disable-pip-version-check", "--upgrade", "pyinstaller"], timeout=1200)
    if code != 0:
        log("PyInstaller Installation fehlgeschlagen: " + out[-3000:])
        message("PyInstaller konnte nicht installiert werden.\nSiehe data\\runtime.log", error=True)
        return 1

    build_dir = DATA / "exe-build"
    shutil.rmtree(build_dir, ignore_errors=True)
    build_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        python, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--noconsole",
        "--name", "WhatsAppWebPortable", "--distpath", str(ROOT), "--workpath", str(build_dir / "work"),
        "--specpath", str(build_dir), "--exclude-module", "playwright",
        "--add-data", f"{SCRIPT}{os.pathsep}embedded",
    ]
    if SETUP_BAT.exists():
        cmd += ["--add-data", f"{SETUP_BAT}{os.pathsep}embedded"]
    if FEATURES_BAT.exists():
        cmd += ["--add-data", f"{FEATURES_BAT}{os.pathsep}embedded"]
    if ICON.exists():
        cmd += ["--icon", str(ICON), "--add-data", f"{ICON}{os.pathsep}embedded/assets"]
    cmd += [str(SCRIPT)]
    code, out = run(cmd, timeout=1800)
    if code != 0:
        log("EXE Build fehlgeschlagen: " + out[-5000:])
        message("EXE-Build fehlgeschlagen.\nSiehe data\\runtime.log", error=True)
        return 1
    shutil.rmtree(build_dir, ignore_errors=True)
    create_shortcut(show_result=False)
    message(
        "EXE erstellt:\n" + str(LAUNCHER_EXE) +
        "\n\nEnthalten: App-Code, Setup/Features und Icon. "
        "Fehlende Projektdateien/Shortcut werden beim EXE-Start selbst repariert; "
        "Playwright/Chromium bleiben extern und aktualisierbar."
    )
    return 0


def _copy_if_changed(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        if target.exists() and source.read_bytes() == target.read_bytes():
            return
    except OSError:
        pass
    shutil.copy2(source, target)


def _copy_if_missing(source: Path, target: Path) -> bool:
    """Restores a user-facing project file only when it is missing.

    Existing source files are deliberately not overwritten by an older EXE.
    """
    if target.exists() or not source.exists():
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    return True


def frozen_bootstrap() -> int:
    """One-file EXE: entpackt nur den eingebetteten App-Code in die verwaltete
    Runtime, richtet .venv/Playwright bei Bedarf ein und startet die App daraus.
    Damit bleibt Chromium/Playwright unabhängig von der EXE aktualisierbar.
    """
    root = Path(sys.executable).resolve().parent
    meipass = Path(getattr(sys, "_MEIPASS", root))
    embedded = meipass / "embedded"
    managed_script = root / "runtime" / "app" / "WhatsAppWeb.pyw"
    embedded_script = embedded / "WhatsAppWeb.pyw"
    embedded_setup = embedded / "Setup.bat"
    embedded_features = embedded / "Features.bat"
    embedded_icon = embedded / "assets" / "whatsapp_web_py.ico"
    if not embedded_script.exists():
        message("Eingebetteter WhatsAppWeb.pyw-Code fehlt in der EXE.", error=True)
        return 10

    # Die verwaltete Laufzeitkopie folgt immer der EXE-Version. Benutzerdateien
    # im Hauptordner werden dagegen ausschließlich wiederhergestellt, wenn sie
    # wirklich fehlen, damit eine neuere manuelle Version nicht downgraded wird.
    _copy_if_changed(embedded_script, managed_script)
    restored: list[str] = []
    if _copy_if_missing(embedded_script, root / "WhatsAppWeb.pyw"):
        restored.append("WhatsAppWeb.pyw")
    if _copy_if_missing(embedded_setup, root / "Setup.bat"):
        restored.append("Setup.bat")
    if _copy_if_missing(embedded_features, root / "Features.bat"):
        restored.append("Features.bat")
    if embedded_icon.exists():
        _copy_if_changed(embedded_icon, root / "assets" / "whatsapp_web_py.ico")
    if restored:
        try:
            data_dir = root / "data"
            data_dir.mkdir(parents=True, exist_ok=True)
            with (data_dir / "runtime.log").open("a", encoding="utf-8") as f:
                f.write(f"[{dt.datetime.now().isoformat(timespec='seconds')}] EXE Self-Heal: wiederhergestellt: {', '.join(restored)}\n")
        except OSError:
            pass

    env = os.environ.copy()
    env["WA_PORTABLE_ROOT"] = str(root)
    env["WA_APP_SCRIPT"] = str(managed_script)
    env["WA_SHORTCUT_TARGET"] = str(Path(sys.executable).resolve())

    venv_python = root / ".venv" / "Scripts" / "python.exe"
    venv_pythonw = root / ".venv" / "Scripts" / "pythonw.exe"
    first_setup = not (root / "data" / "exe_setup_complete").exists()
    if not venv_python.exists() or not venv_pythonw.exists():
        py = shutil.which("py")
        python = shutil.which("python")
        creator = [py, "-3"] if py else ([python] if python else [])
        if not creator:
            message(
                "Für die dynamisch aktualisierbare Runtime wird einmalig Python 3 benötigt.\n"
                "Python wurde auf diesem PC nicht gefunden.", error=True
            )
            return 11
        code = subprocess.call(creator + ["-m", "venv", str(root / ".venv")], cwd=str(root), env=env, **win_hidden_kwargs())
        if code != 0 or not venv_python.exists():
            message("Die lokale .venv konnte von der EXE nicht erstellt werden.", error=True)
            return 12
        first_setup = True

    if first_setup:
        # Setup-Logik ist Teil der EXE; Setup.bat wird nicht benötigt.
        code = subprocess.call([str(venv_python), str(managed_script), "--update-runtime", "--quiet"], cwd=str(root), env=env, **win_hidden_kwargs())
        if code != 0:
            message("Playwright/Chromium konnten beim EXE-Setup nicht eingerichtet werden.\nSiehe data\\runtime.log", error=True)
            return 13
        subprocess.call([str(venv_python), str(managed_script), "--set-theme", "dark", "--quiet"], cwd=str(root), env=env, **win_hidden_kwargs())
        subprocess.call([str(venv_python), str(managed_script), "--set-microphone", "on", "--quiet"], cwd=str(root), env=env, **win_hidden_kwargs())
        marker = root / "data" / "exe_setup_complete"
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(VERSION, encoding="utf-8")

    # Self-Heal der Verknüpfung ist absichtlich NICHT an first_setup gekoppelt.
    # Löscht der Benutzer die .lnk oder verschiebt den portablen Ordner, wird sie
    # beim nächsten EXE-Start mit dem aktuellen EXE-Pfad neu erzeugt.
    shortcut = root / f"{APP_NAME}.lnk"
    shortcut_state_path = root / "data" / "exe_shortcut_state.json"
    expected_shortcut_state = {"version": VERSION, "target": str(Path(sys.executable).resolve())}
    try:
        current_shortcut_state = json.loads(shortcut_state_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        current_shortcut_state = {}
    shortcut_refresh = (not shortcut.exists()) or current_shortcut_state != expected_shortcut_state
    if shortcut_refresh:
        code = subprocess.call([str(venv_python), str(managed_script), "--create-shortcut", "--quiet"], cwd=str(root), env=env, **win_hidden_kwargs())
        if code == 0 and shortcut.exists():
            shortcut_state_path.parent.mkdir(parents=True, exist_ok=True)
            shortcut_state_path.write_text(json.dumps(expected_shortcut_state, ensure_ascii=False, indent=2), encoding="utf-8")
        else:
            message("Die portable Verknüpfung konnte nicht automatisch wiederhergestellt werden.\nDie App startet trotzdem. Siehe data\\runtime.log", error=True)

    # EXE-Modus: bewusst python.exe + CREATE_NO_WINDOW statt pythonw.exe.
    # Damit bleibt der Start komplett ohne CMD-Fenster, aber selbst Fehler des
    # Python-Interpreters vor guarded_entry() landen in einer Diagnose-Datei.
    child_log = root / "data" / "python-child.log"
    child_log.parent.mkdir(parents=True, exist_ok=True)
    with child_log.open("a", encoding="utf-8", errors="replace") as capture:
        capture.write(f"\n--- Start {dt.datetime.now().isoformat(timespec='seconds')} / EXE {VERSION} ---\n")
        capture.flush()
        proc = subprocess.run(
            [str(venv_python), str(managed_script)],
            cwd=str(root), env=env, check=False,
            stdout=capture, stderr=subprocess.STDOUT,
            **win_hidden_kwargs(),
        )
    if proc.returncode != 0:
        log_path = root / "data" / "runtime.log"
        chunks: list[str] = []
        for candidate in (log_path, child_log):
            try:
                lines = candidate.read_text(encoding="utf-8", errors="replace").splitlines(True)[-14:]
                if lines:
                    chunks.append(f"[{candidate.name}]\n" + "".join(lines))
            except OSError:
                pass
        tail = "\n\n" + "\n".join(chunks) if chunks else ""
        message(f"WhatsApp konnte nicht gestartet werden (Code {proc.returncode}).{tail}", error=True)
    return int(proc.returncode)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=APP_NAME)
    p.add_argument("--setup", action="store_true")
    p.add_argument("--update-runtime", action="store_true")
    p.add_argument("--repair", action="store_true")
    p.add_argument("--reset-profile", action="store_true")
    p.add_argument("--create-shortcut", action="store_true")
    p.add_argument("--build-launcher-exe", action="store_true")
    p.add_argument("--set-theme", choices=["dark", "light", "system"])
    p.add_argument("--set-microphone", choices=["on", "off"])
    p.add_argument("--quiet", action="store_true")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    if args.setup:
        return setup_project(show_result=not args.quiet)
    if args.update_runtime:
        return update_runtime(show_result=not args.quiet)
    if args.repair:
        return repair_runtime(show_result=not args.quiet)
    if args.reset_profile:
        return reset_profile()
    if args.create_shortcut:
        return create_shortcut(show_result=not args.quiet)
    if args.build_launcher_exe:
        return build_launcher_exe()
    if args.set_theme:
        return set_theme(args.set_theme, show_result=not args.quiet)
    if args.set_microphone:
        return set_microphone(args.set_microphone == "on", show_result=not args.quiet)

    instance = SingleInstance()
    try:
        if instance.already_running:
            focus_existing()
            return 0
        return launch()
    finally:
        instance.close()


def guarded_entry() -> int:
    try:
        return frozen_bootstrap() if FROZEN else main()
    except SystemExit:
        raise
    except BaseException as exc:
        try:
            log("UNGEFANGENER STARTFEHLER:\n" + traceback.format_exc())
        except Exception:
            pass
        message(
            f"Unerwarteter Startfehler: {type(exc).__name__}: {exc}\n\n"
            f"Details: {LOG}", error=True
        )
        return 99


if __name__ == "__main__":
    raise SystemExit(guarded_entry())
