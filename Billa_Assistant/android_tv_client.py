"""
Direct Android TV / Google TV controller over Wi-Fi using ADB TCP/IP (adb-shell).
No external adb.exe binary required.
"""
from __future__ import annotations

import concurrent.futures
import os
import re
import socket
from typing import Any, Dict, List, Optional

from adb_shell.adb_device import AdbDeviceTcp
from adb_shell.auth.keygen import keygen
from adb_shell.auth.sign_pythonrsa import PythonRSASigner


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_ADBKEY_PATH = os.path.join(BASE_DIR, ".adbkey")

# Standard Android TV package IDs
ANDROID_TV_APPS: Dict[str, List[str]] = {
    "YouTube": ["com.google.android.youtube.tv", "com.google.android.youtube"],
    "Netflix": ["com.netflix.ninja", "com.netflix.mediaclient"],
    "Prime Video": ["com.amazon.amazonvideo.livingroom", "com.amazon.avod.thirdpartyclient"],
    "Hotstar": ["in.startv.hotstar", "in.startv.hotstar.dplus"],
    "JioCinema": ["com.jio.media.ondemand", "com.viacom18.tv.jiocinema"],
    "Spotify": ["com.spotify.tv.android", "com.spotify.music"],
}

# Android KeyEvent constants
KEYCODES: Dict[str, int] = {
    "home": 3,
    "back": 4,
    "dpad_up": 19,
    "dpad_down": 20,
    "dpad_left": 21,
    "dpad_right": 22,
    "dpad_center": 23,
    "ok": 23,
    "volume_up": 24,
    "volume_down": 25,
    "power": 26,
    "play_pause": 85,
    "media_next": 87,
    "media_prev": 88,
    "mute": 164,
    "channel_up": 166,
    "channel_down": 167,
    "wakeup": 224,
    "sleep": 223,
    "enter": 66,
}


class AndroidTVError(Exception):
    """Structured error from Android TV ADB control."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def _get_local_subnet_prefixes() -> List[str]:
    prefixes = set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        parts = ip.split(".")
        if len(parts) == 4:
            prefixes.add(".".join(parts[:3]))
    except Exception:
        pass
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127."):
                parts = ip.split(".")
                if len(parts) == 4:
                    prefixes.add(".".join(parts[:3]))
    except Exception:
        pass
    return list(prefixes)


def scan_lan_android_tvs(port: int = 5555, timeout: float = 0.35) -> List[Dict[str, Any]]:
    """Fast parallel scan on local Wi-Fi subnet for devices listening on ADB port 5555."""
    prefixes = _get_local_subnet_prefixes()
    if not prefixes:
        return []

    candidates = [f"{prefix}.{i}" for prefix in prefixes for i in range(1, 255)]
    found: List[Dict[str, Any]] = []

    def probe(ip: str) -> Optional[Dict[str, Any]]:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        try:
            if sock.connect_ex((ip, port)) == 0:
                return {"ip": ip, "port": port}
        except Exception:
            return None
        finally:
            sock.close()
        return None

    with concurrent.futures.ThreadPoolExecutor(max_workers=64) as pool:
        for res in pool.map(probe, candidates):
            if res:
                found.append(res)
    return found


class AndroidTVClient:
    """Controls an Android TV over Wi-Fi ADB TCP/IP."""

    def __init__(self, host: str = "", port: int = 5555, key_path: str = DEFAULT_ADBKEY_PATH):
        self.host = (host or "").strip()
        self.port = int(port or 5555)
        self.key_path = key_path
        self._device: Optional[AdbDeviceTcp] = None

    def is_configured(self) -> bool:
        return bool(self.host)

    def configure(self, host: str, port: int = 5555) -> None:
        self.disconnect()
        self.host = (host or "").strip()
        self.port = int(port or 5555)

    def _ensure_signer(self) -> PythonRSASigner:
        priv_path = self.key_path
        pub_path = f"{self.key_path}.pub"
        if not os.path.exists(priv_path) or not os.path.exists(pub_path):
            keygen(priv_path)
        with open(pub_path, "r", encoding="utf-8") as f:
            pub = f.read()
        with open(priv_path, "r", encoding="utf-8") as f:
            priv = f.read()
        return PythonRSASigner(pub, priv)

    def connect(self, auth_timeout_s: float = 12.0) -> AdbDeviceTcp:
        if not self.is_configured():
            raise AndroidTVError("Android TV IP address is not configured.")
        if self._device is not None and self._device.available:
            return self._device

        signer = self._ensure_signer()
        dev = AdbDeviceTcp(self.host, self.port, default_transport_timeout_s=5.0)
        try:
            dev.connect(rsa_keys=[signer], auth_timeout_s=auth_timeout_s, read_timeout_s=8.0)
        except Exception as exc:
            raise AndroidTVError(
                f"Could not connect to Android TV at {self.host}:{self.port}. "
                f"Check TV Wi-Fi, enable Network/USB Debugging, and accept the pairing popup on TV. ({exc})"
            ) from exc
        self._device = dev
        return dev

    def disconnect(self) -> None:
        if self._device is not None:
            try:
                self._device.close()
            except Exception:
                pass
            self._device = None

    def shell(self, cmd: str) -> str:
        last_exc = None
        for attempt in range(2):
            try:
                dev = self.connect()
                return dev.shell(cmd, read_timeout_s=8.0)
            except Exception as exc:
                last_exc = exc
                self.disconnect()
        raise AndroidTVError(f"Android TV command failed: {last_exc}")

    def test_connection(self) -> Dict[str, Any]:
        model = self.shell("getprop ro.product.model").strip()
        manufacturer = self.shell("getprop ro.product.manufacturer").strip()
        android_ver = self.shell("getprop ro.build.version.release").strip()
        return {
            "host": self.host,
            "port": self.port,
            "model": model or "Android TV",
            "manufacturer": manufacturer,
            "android_version": android_ver,
        }

    def send_key(self, key_name: str) -> str:
        code = KEYCODES.get(key_name.lower())
        if code is None:
            raise AndroidTVError(f"Unsupported Android TV key: {key_name}")
        return self.shell(f"input keyevent {code}")

    def send_digits_channel(self, channel_num: int) -> None:
        digits = str(max(1, int(channel_num)))
        # Keycodes: '0' = 7 .. '9' = 16
        cmds = [f"input keyevent {7 + int(d)}" for d in digits]
        cmds.append(f"input keyevent {KEYCODES['enter']}")
        self.shell(" && ".join(cmds))

    def set_volume_level(self, level: int) -> None:
        target = max(0, min(100, int(level)))
        # Most Android TVs use 0-15 or 0-25 or 0-100 media volume range; try media_session first
        out = self.shell("cmd media_session volume --stream 3 --get 2>&1 || true")
        m = re.search(r"range\s+is\s+\[(\d+)\.\.(\d+)\]", out)
        if m:
            max_v = max(1, int(m.group(2)))
            scaled = round((target / 100.0) * max_v)
            self.shell(f"cmd media_session volume --stream 3 --set {scaled}")
            return
        # Fallback: step down/up if media_session --get format differs
        self.shell(f"cmd media_session volume --stream 3 --set {max(0, min(15, round(target * 15 / 100)))}")

    def open_app(self, app_name: str) -> str:
        packages = ANDROID_TV_APPS.get(app_name, [])
        if not packages:
            raise AndroidTVError(f"Unknown TV app: {app_name}")
        for pkg in packages:
            out = self.shell(f"monkey -p {pkg} -c android.intent.category.LAUNCHER 1 2>&1")
            if "Events injected" in out or "No activities found" not in out:
                return pkg
        raise AndroidTVError(f"{app_name} is not installed on this Android TV.")

    def execute(self, action: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        params = params or {}
        if action == "on":
            self.send_key("wakeup")
        elif action == "off":
            self.send_key("sleep")
        elif action == "mute":
            self.send_key("mute")
        elif action == "unmute":
            self.send_key("mute")
        elif action == "volume_up":
            self.send_key("volume_up")
        elif action == "volume_down":
            self.send_key("volume_down")
        elif action == "set_volume":
            self.set_volume_level(int(params.get("volume", 25)))
        elif action == "channel_up":
            self.send_key("channel_up")
        elif action == "channel_down":
            self.send_key("channel_down")
        elif action == "set_channel":
            self.send_digits_channel(int(params.get("channel", 1)))
        elif action == "open_app":
            pkg = self.open_app(str(params.get("app", "YouTube")))
            return {"target": "android_tv_adb", "package": pkg}
        elif action in KEYCODES:
            self.send_key(action)
        else:
            raise AndroidTVError(f"Unsupported TV action: {action}")
        return {"target": "android_tv_adb", "action": action}
