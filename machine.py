"""Lettura dello stato della macchina e azioni locali senza shell."""

import ctypes
import json
import os
import platform
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent

def _read_system_file(path):
    try:
        with open(path, "r", encoding="ascii") as source:
            return source.read().strip()
    except OSError:
        return ""


def _battery_status():
    """Read the first battery reported by the Linux power-supply class."""
    base = Path("/sys/class/power_supply")
    try:
        entries = sorted(base.iterdir())
    except OSError:
        return None
    for entry in entries:
        if not entry.name.upper().startswith("BAT"):
            continue
        capacity = _read_system_file(entry / "capacity")
        status = _read_system_file(entry / "status")
        if not capacity:
            continue
        try:
            percent = int(capacity)
        except ValueError:
            continue
        return {"percent": max(0, min(100, percent)), "status": status or "unknown"}
    return None


def _cpu_temperature():
    base = Path("/sys/class/thermal")
    try:
        zones = sorted(base.glob("thermal_zone*/temp"))
    except OSError:
        return None
    for zone in zones:
        raw = _read_system_file(zone)
        try:
            value = int(raw)
        except ValueError:
            continue
        # Le zone riportano milligradi su Linux.
        return round(value / 1000, 1) if value > 1000 else round(float(value), 1)
    return None


def _run_machine_command(command, timeout=5):
    try:
        completed = subprocess.run(
            command, capture_output=True, text=True, timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ValueError(f"Comando di sistema non disponibile: {error}") from None
    output = (completed.stdout or completed.stderr or "").strip()
    if completed.returncode != 0:
        raise ValueError(output[:500] or "Comando di sistema non riuscito.")
    return output[:2000]


def _audio_command(action, value=None, muted=None):
    if shutil.which("wpctl"):
        if action == "mute":
            target = "1" if muted is True else "0" if muted is False else "toggle"
            return ["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", target]
        if value is not None:
            return ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{value}%"]
        return ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "5%+"]
    if shutil.which("pactl"):
        if action == "mute":
            target = "1" if muted is True else "0" if muted is False else "toggle"
            return ["pactl", "set-sink-mute", "@DEFAULT_SINK@", target]
        if value is not None:
            return ["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{value}%"]
        return ["pactl", "set-sink-volume", "@DEFAULT_SINK@", "+5%"]
    if shutil.which("amixer"):
        if action == "mute":
            return ["amixer", "-q", "sset", "Master", "toggle"]
        return ["amixer", "-q", "sset", "Master", f"{value if value is not None else 5}%"]
    return None


def control_machine(arguments):
    """Legge o controlla la macchina che esegue NOKK, senza shell."""
    if not isinstance(arguments, dict):
        raise ValueError("Argomenti macchina non validi.")
    action = arguments.get("action")
    if action == "status":
        return machine_status()
    if action == "processes":
        if os.name == "nt":
            output = _run_machine_command([
                "tasklist", "/FO", "TABLE", "/NH",
            ])
        else:
            output = _run_machine_command([
                "ps", "-eo", "pid,comm,%cpu,%mem", "--sort=-%cpu",
            ])
        return {"ok": True, "action": action, "output": "\n".join(output.splitlines()[:15])}
    if action == "network":
        if shutil.which("nmcli"):
            output = _run_machine_command([
                "nmcli", "-t", "-f", "NAME,DEVICE,STATE", "connection", "show",
                "--active",
            ])
        else:
            output = _run_machine_command(["ip", "-brief", "address"])
        return {"ok": True, "action": action, "output": output}
    if action == "volume":
        value = arguments.get("value")
        if value is not None:
            if (
                not isinstance(value, int)
                or isinstance(value, bool)
                or not 0 <= value <= 100
            ):
                raise ValueError("Il volume deve essere un numero tra 0 e 100.")
        command = _audio_command("volume", value=value)
        if command is None:
            raise ValueError("Nessun mixer audio supportato su questa macchina.")
        _run_machine_command(command)
        return {
            "ok": True, "action": action,
            "message": f"Volume impostato al {value}%." if value is not None else "Volume aumentato.",
        }
    if action == "volume_up":
        command = _audio_command("volume", value=None)
        if command is None:
            raise ValueError("Nessun mixer audio supportato su questa macchina.")
        if shutil.which("amixer"):
            command[-1] = "5%+"
        _run_machine_command(command)
        return {"ok": True, "action": action, "message": "Volume aumentato."}
    if action == "volume_down":
        command = _audio_command("volume", value=None)
        if command is None:
            raise ValueError("Nessun mixer audio supportato su questa macchina.")
        if shutil.which("wpctl"):
            command[-1] = "5%-"
        elif shutil.which("pactl"):
            command[-1] = "-5%"
        elif shutil.which("amixer"):
            command[-1] = "5%-"
        _run_machine_command(command)
        return {"ok": True, "action": action, "message": "Volume diminuito."}
    if action == "mute":
        muted = arguments.get("muted")
        if muted is not None and not isinstance(muted, bool):
            raise ValueError("Lo stato del silenziamento non è valido.")
        command = _audio_command("mute", muted=muted)
        if command is None:
            raise ValueError("Nessun mixer audio supportato su questa macchina.")
        _run_machine_command(command)
        return {"ok": True, "action": action, "message": "Audio silenziato o riattivato."}
    if action == "media":
        if not shutil.which("playerctl"):
            raise ValueError("playerctl non è installato: impossibile controllare il lettore musicale.")
        operation = arguments.get("operation") or "play-pause"
        if operation not in {"play-pause", "next", "previous", "stop", "play", "pause"}:
            raise ValueError("Operazione musicale non supportata.")
        _run_machine_command(["playerctl", operation])
        return {"ok": True, "action": action, "message": f"Lettore musicale: {operation}."}
    if action == "lock":
        if os.name == "nt":
            _run_machine_command(["rundll32.exe", "user32.dll,LockWorkStation"])
        elif shutil.which("loginctl"):
            _run_machine_command(["loginctl", "lock-session"])
        elif shutil.which("xdg-screensaver"):
            _run_machine_command(["xdg-screensaver", "lock"])
        else:
            raise ValueError("Blocco schermo non disponibile su questa macchina.")
        return {"ok": True, "action": action, "message": "Schermo bloccato."}
    if action == "notify":
        text = arguments.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > 300:
            raise ValueError("Testo della notifica non valido.")
        if shutil.which("notify-send"):
            _run_machine_command(["notify-send", "-a", "NOKK", "NOKK", text.strip()])
        elif sys.platform == "darwin":
            _run_machine_command([
                "osascript", "-e",
                f'display notification {json.dumps(text.strip())} with title "NOKK"',
            ])
        else:
            raise ValueError("Le notifiche di sistema non sono disponibili su questa macchina.")
        return {"ok": True, "action": action, "message": "Notifica inviata."}
    if action == "open_url":
        url = arguments.get("url")
        if (
            not isinstance(url, str)
            or not url.startswith(("http://", "https://"))
            or len(url) > 2000
        ):
            raise ValueError("Posso aprire solo indirizzi http:// o https://.")
        opened = webbrowser.open(url, new=2)
        if not opened:
            raise ValueError("Nessun browser disponibile per aprire l'indirizzo.")
        return {"ok": True, "action": action, "message": "Indirizzo aperto nel browser."}
    raise ValueError("Azione macchina non supportata.")


def machine_status():
    memory_total = None
    memory_available = None
    if os.name == "nt":
        class MemoryStatus(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        status = MemoryStatus()
        status.dwLength = ctypes.sizeof(MemoryStatus)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            memory_total = status.ullTotalPhys
            memory_available = status.ullAvailPhys
    else:
        try:
            page_size = os.sysconf("SC_PAGE_SIZE")
            memory_total = page_size * os.sysconf("SC_PHYS_PAGES")
            memory_available = page_size * os.sysconf("SC_AVPHYS_PAGES")
        except (AttributeError, OSError, ValueError):
            memory_total = None
            memory_available = None

    uptime_seconds = None
    if os.name == "nt":
        get_tick_count = ctypes.windll.kernel32.GetTickCount64
        get_tick_count.restype = ctypes.c_ulonglong
        uptime_seconds = get_tick_count() // 1000
    else:
        try:
            with open("/proc/uptime", encoding="ascii") as uptime_file:
                uptime_seconds = int(float(uptime_file.read().split()[0]))
        except FileNotFoundError:
            pass

    disk = shutil.disk_usage(APP_DIR)
    load_average = None
    if hasattr(os, "getloadavg"):
        try:
            load_average = [round(value, 2) for value in os.getloadavg()]
        except OSError:
            load_average = None
    return {
        "operating_system": f"{platform.system()} {platform.release()}",
        "python_version": platform.python_version(),
        "processor_count": os.cpu_count(),
        "memory_total": memory_total,
        "memory_available": memory_available,
        "memory_used_percent": (
            round((1 - memory_available / memory_total) * 100, 1)
            if memory_total and memory_available is not None else None
        ),
        "disk_total": disk.total,
        "disk_free": disk.free,
        "uptime_seconds": uptime_seconds,
        "load_average": load_average,
        "cpu_temperature_c": _cpu_temperature(),
        "battery": _battery_status(),
    }
