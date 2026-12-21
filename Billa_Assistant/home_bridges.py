"""
Unified Smart Home Device Hub for Billa:
- Real Atomberg Smart Fan (Official Developer API + simulator fallback)
- Real Android TV / Google TV (Direct Wi-Fi ADB TCP/IP + Home Assistant + Webhook + simulator)
- AC & IR Appliances (Broadlink RM4 IR Blaster + Home Assistant Climate + Webhook + simulator)
"""
from __future__ import annotations

import json
import os
import re
import secrets
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import requests

from android_tv_client import AndroidTVClient, AndroidTVError
from atomberg_client import AtombergClient, AtombergError
from ir_ac_client import BroadlinkError, BroadlinkIRClient, dispatch_home_assistant


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "billa_config.json")
STATE_PATH = os.path.join(BASE_DIR, "billa_state.json")


DEFAULT_CONFIG: Dict[str, Any] = {
    "assistant_name": "Billa",
    "reply_lang": "auto",        # auto | bhojpuri | hindi | english
    "listen_lang": "hi-IN",      # hi-IN | en-IN
    "wake_mode": True,
    "atomberg": {
        "enabled": False,
        "api_key": "",
        "refresh_token": "",
        "device_id": "",
        "device_name": "Atomberg Smart Fan",
        "devices": [],
    },
    "android_tv": {
        "enabled": False,
        "host": "",
        "port": 5555,
        "model": "Living Room Android TV",
    },
    "broadlink": {
        "enabled": False,
        "host": "",
        "model": "Broadlink IR Blaster",
    },
    "bridges": {
        "ac_webhook_url": "",
        "tv_webhook_url": "",
        "ha_url": "",
        "ha_token": "",
        "ha_ac_entity": "",
        "ha_tv_entity": "",
    },
    "security": {
        "session_secret": "",
    },
    "users": [],
}

DEFAULT_STATE: Dict[str, Any] = {
    "fan": {
        "name": "Atomberg Smart Fan",
        "power": False,
        "speed": 3,
        "sleep": False,
        "timer": 0,
        "led": False,
        "brightness": 80,
        "light_mode": "daylight",
        "online": True,
        "mode": "simulator",
    },
    "ac": {
        "name": "Bedroom Split AC",
        "power": False,
        "temperature": 24,
        "mode": "cool",
        "fan_speed": "auto",
        "online": True,
        "mode_source": "simulator",
    },
    "tv": {
        "name": "Living Room Android TV",
        "power": False,
        "volume": 25,
        "muted": False,
        "channel": 101,
        "app": "Live TV",
        "online": True,
        "mode_source": "simulator",
    },
    "history": [],
}


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


class SmartHomeHub:
    """Controller managing Atomberg Fan, Android TV, AC/IR Blaster, and Home Assistant bridges."""

    def __init__(self, config_path: str = CONFIG_PATH, state_path: str = STATE_PATH):
        self.config_path = config_path
        self.state_path = state_path
        self.config = self._load_json(self.config_path, DEFAULT_CONFIG)
        self.state = self._load_json(self.state_path, DEFAULT_STATE)

        at_cfg = self.config.get("atomberg", {})
        self.atomberg = AtombergClient(
            api_key=at_cfg.get("api_key", ""),
            refresh_token=at_cfg.get("refresh_token", ""),
        )
        tv_cfg = self.config.get("android_tv", {})
        self.android_tv = AndroidTVClient(
            host=tv_cfg.get("host", ""),
            port=int(tv_cfg.get("port", 5555) or 5555),
        )
        self.ir_client = BroadlinkIRClient()
        self._ensure_security_defaults()

    def _ensure_security_defaults(self) -> None:
        sec = self.config.setdefault("security", {})
        changed = False
        if not sec.get("session_secret"):
            sec["session_secret"] = secrets.token_hex(32)
            changed = True
        for legacy_key in ("pin_enabled", "pin_salt", "pin_hash", "is_default_pin"):
            if legacy_key in sec:
                sec.pop(legacy_key, None)
                changed = True
        if not isinstance(self.config.get("users"), list):
            self.config["users"] = []
            changed = True
        if changed:
            self._save_config()

    def get_session_secret(self) -> str:
        self._ensure_security_defaults()
        return self.config["security"]["session_secret"]

    @staticmethod
    def normalize_mobile(raw: str) -> str:
        cleaned = re.sub(r"[\s\-()]+", "", str(raw or "").strip())
        if cleaned.startswith("+91") and len(cleaned) == 13:
            cleaned = cleaned[3:]
        elif cleaned.startswith("91") and len(cleaned) == 12:
            cleaned = cleaned[2:]
        elif cleaned.startswith("0") and len(cleaned) == 11:
            cleaned = cleaned[1:]
        if not re.fullmatch(r"\d{10}", cleaned):
            return ""
        return cleaned

    def has_accounts(self) -> bool:
        return len(self.config.get("users") or []) > 0

    def find_user(self, mobile: str) -> Optional[Dict[str, Any]]:
        norm = self.normalize_mobile(mobile)
        if not norm:
            return None
        for u in self.config.get("users", []):
            if u.get("mobile") == norm:
                return u
        return None

    def register_user(self, mobile: str, name: str = "") -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        norm = self.normalize_mobile(mobile)
        if not norm:
            return False, "Please enter a valid 10-digit mobile number.", None
        if self.find_user(norm):
            return False, "Ye mobile number pehle se registered hai. Ab Login karein!", None
        user = {
            "mobile": norm,
            "name": (name or "").strip() or "Owner",
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        self.config.setdefault("users", []).append(user)
        self._save_config()
        return True, "Account ban gaya! Ab apne mobile number se Login karein.", user

    def authenticate_mobile(self, mobile: str) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        norm = self.normalize_mobile(mobile)
        if not norm:
            return False, "Please enter a valid 10-digit mobile number.", None
        user = self.find_user(norm)
        if not user:
            return False, "Is mobile number ka account nahi mila. Pehle Create Account karein!", None
        return True, "Login successful!", user

    @staticmethod
    def _load_json(path: str, default: Dict[str, Any]) -> Dict[str, Any]:
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                return _deep_merge(default, loaded)
            except Exception:
                pass
        return json.loads(json.dumps(default))

    def _save_config(self) -> None:
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump(self.config, f, indent=2, ensure_ascii=False)

    def _save_state(self) -> None:
        with open(self.state_path, "w", encoding="utf-8") as f:
            json.dump(self.state, f, indent=2, ensure_ascii=False)

    def get_public_config(self) -> Dict[str, Any]:
        cfg = json.loads(json.dumps(self.config))
        at = cfg.get("atomberg", {})
        key = at.get("api_key", "")
        tok = at.get("refresh_token", "")
        at["has_credentials"] = bool(key and tok)
        at["api_key_masked"] = (key[:6] + "..." + key[-4:]) if len(key) > 10 else ("***" if key else "")
        at["refresh_token_masked"] = (tok[:8] + "..." + tok[-4:]) if len(tok) > 12 else ("***" if tok else "")
        at.pop("api_key", None)
        at.pop("refresh_token", None)

        br = cfg.get("bridges", {})
        hat = br.get("ha_token", "")
        br["has_ha_token"] = bool(hat)
        br.pop("ha_token", None)

        cfg.pop("security", None)
        cfg["has_accounts"] = self.has_accounts()
        cfg["ir_learned_slots"] = self.ir_client.list_learned_keys()
        return cfg

    def configure_atomberg(self, api_key: str, refresh_token: str, device_id: str = "", enabled: bool = True) -> Dict[str, Any]:
        at = self.config["atomberg"]
        if api_key.strip():
            at["api_key"] = api_key.strip()
        if refresh_token.strip():
            at["refresh_token"] = refresh_token.strip()
        at["enabled"] = bool(enabled and at.get("api_key") and at.get("refresh_token"))

        self.atomberg.update_credentials(at.get("api_key", ""), at.get("refresh_token", ""))
        devices: List[Dict[str, Any]] = []
        if at["enabled"]:
            devices = self.atomberg.get_list_of_devices()
            at["devices"] = devices
            if device_id.strip():
                at["device_id"] = device_id.strip()
            elif not at.get("device_id") and devices:
                at["device_id"] = devices[0].get("device_id", "")
            matched = next((d for d in devices if d.get("device_id") == at.get("device_id")), None)
            if matched:
                at["device_name"] = matched.get("name") or matched.get("model") or "Atomberg Smart Fan"
                self.state["fan"]["name"] = at["device_name"]
                self.state["fan"]["mode"] = "atomberg_live"
            self.sync_atomberg_state()
        else:
            self.state["fan"]["mode"] = "simulator"

        self._save_config()
        self._save_state()
        return {"devices": devices, "selected_device_id": at.get("device_id", ""), "enabled": at["enabled"]}

    def configure_android_tv(self, host: str, port: int = 5555, enabled: bool = True) -> Dict[str, Any]:
        tv_cfg = self.config["android_tv"]
        tv_cfg["host"] = (host or "").strip()
        tv_cfg["port"] = int(port or 5555)
        tv_cfg["enabled"] = bool(enabled and tv_cfg["host"])
        self.android_tv.configure(tv_cfg["host"], tv_cfg["port"])

        info: Dict[str, Any] = {}
        if tv_cfg["enabled"]:
            info = self.android_tv.test_connection()
            tv_cfg["model"] = f"{info.get('manufacturer', '')} {info.get('model', 'Android TV')}".strip()
            self.state["tv"]["name"] = tv_cfg["model"]
            self.state["tv"]["mode_source"] = "android_tv_adb"
            self.state["tv"]["online"] = True
        else:
            self.state["tv"]["mode_source"] = "simulator"

        self._save_config()
        self._save_state()
        return {"enabled": tv_cfg["enabled"], "info": info}

    def configure_broadlink(self, host: str, enabled: bool = True) -> Dict[str, Any]:
        bl_cfg = self.config["broadlink"]
        bl_cfg["host"] = (host or "").strip()
        bl_cfg["enabled"] = bool(enabled)
        if bl_cfg["enabled"]:
            self.state["ac"]["mode_source"] = "broadlink_ir"
        else:
            self.state["ac"]["mode_source"] = "simulator"
        self._save_config()
        self._save_state()
        return bl_cfg

    def sync_atomberg_state(self) -> Dict[str, Any]:
        at = self.config.get("atomberg", {})
        if not (at.get("enabled") and self.atomberg.is_configured() and at.get("device_id")):
            return self.state["fan"]

        states = self.atomberg.get_device_state(at["device_id"])
        if states:
            st = states[0]
            fan = self.state["fan"]
            for k in ("power", "speed", "sleep", "timer", "led", "brightness", "light_mode", "online"):
                if k in st and st[k] is not None:
                    fan[k] = st[k]
            fan["mode"] = "atomberg_live"
            self._save_state()
        return self.state["fan"]

    def update_preferences(self, data: Dict[str, Any]) -> Dict[str, Any]:
        for k in ("reply_lang", "listen_lang", "wake_mode"):
            if k in data:
                self.config[k] = data[k]
        if isinstance(data.get("bridges"), dict):
            for bk, bv in data["bridges"].items():
                if bk in self.config["bridges"]:
                    if bk == "ha_token" and not str(bv).strip():
                        continue
                    self.config["bridges"][bk] = str(bv).strip()
            if self.config["bridges"].get("ha_url") and self.config["bridges"].get("ha_ac_entity"):
                self.state["ac"]["mode_source"] = "home_assistant"
            elif self.config["bridges"].get("ac_webhook_url"):
                self.state["ac"]["mode_source"] = "webhook"
        self._save_config()
        self._save_state()
        return self.get_public_config()

    def _dispatch_fan(self, command: Dict[str, Any]) -> Dict[str, Any]:
        at = self.config.get("atomberg", {})
        if at.get("enabled") and self.atomberg.is_configured() and at.get("device_id"):
            _, resp = self.atomberg.send_command(at["device_id"], command)
            return {"target": "atomberg_live", "api_response": resp}
        return {"target": "simulator"}

    def _dispatch_tv(self, action: str, params: Dict[str, Any]) -> Dict[str, Any]:
        tv_cfg = self.config.get("android_tv", {})
        if tv_cfg.get("enabled") and self.android_tv.is_configured():
            return self.android_tv.execute(action, params)

        bridges = self.config.get("bridges", {})
        if bridges.get("ha_url") and bridges.get("ha_token") and bridges.get("ha_tv_entity"):
            ha_map = {
                "on": ("turn_on", {}),
                "off": ("turn_off", {}),
                "mute": ("volume_mute", {"is_volume_muted": True}),
                "unmute": ("volume_mute", {"is_volume_muted": False}),
                "volume_up": ("volume_up", {}),
                "volume_down": ("volume_down", {}),
                "play_pause": ("media_play_pause", {}),
            }
            if action in ha_map:
                srv, extra = ha_map[action]
                return dispatch_home_assistant(
                    bridges["ha_url"], bridges["ha_token"], bridges["ha_tv_entity"], "media_player", srv, extra
                )

        webhook_url = (bridges.get("tv_webhook_url") or "").strip()
        if webhook_url:
            r = requests.post(webhook_url, json={"device": "tv", "action": action, **self.state["tv"]}, timeout=5)
            return {"target": "webhook", "status_code": r.status_code}
        return {"target": "simulator"}

    def _dispatch_ac(self, action: str, ac_state: Dict[str, Any]) -> Dict[str, Any]:
        bl_cfg = self.config.get("broadlink", {})
        if bl_cfg.get("enabled"):
            slot = "ac_off" if action == "off" else (f"ac_{ac_state.get('temperature', 24)}" if f"ac_{ac_state.get('temperature', 24)}" in self.ir_client.codes else "ac_on")
            if self.ir_client.send_slot(slot, host=bl_cfg.get("host", "")):
                return {"target": "broadlink_ir", "slot": slot}

        bridges = self.config.get("bridges", {})
        if bridges.get("ha_url") and bridges.get("ha_token") and bridges.get("ha_ac_entity"):
            if action == "off":
                return dispatch_home_assistant(bridges["ha_url"], bridges["ha_token"], bridges["ha_ac_entity"], "climate", "turn_off")
            if action == "on":
                return dispatch_home_assistant(bridges["ha_url"], bridges["ha_token"], bridges["ha_ac_entity"], "climate", "turn_on")
            if action in ("set_temp", "temp_up", "temp_down"):
                return dispatch_home_assistant(
                    bridges["ha_url"], bridges["ha_token"], bridges["ha_ac_entity"],
                    "climate", "set_temperature", {"temperature": ac_state.get("temperature", 24)}
                )
            if action == "set_mode":
                return dispatch_home_assistant(
                    bridges["ha_url"], bridges["ha_token"], bridges["ha_ac_entity"],
                    "climate", "set_hvac_mode", {"hvac_mode": ac_state.get("mode", "cool")}
                )

        webhook_url = (bridges.get("ac_webhook_url") or "").strip()
        if webhook_url:
            r = requests.post(webhook_url, json={"device": "ac", "action": action, **ac_state}, timeout=5)
            return {"target": "webhook", "status_code": r.status_code}
        return {"target": "simulator"}

    def execute_intent(self, intent: Dict[str, Any]) -> Dict[str, Any]:
        dev = intent.get("device")
        act = intent.get("action")
        params = intent.get("params", {})
        execution: Dict[str, Any] = {"ok": True, "offline_error": False}

        try:
            if dev == "all" and act in ("on", "off"):
                power_val = act == "on"
                self.state["fan"]["power"] = power_val
                self.state["ac"]["power"] = power_val
                self.state["tv"]["power"] = power_val
                execution["fan"] = self._dispatch_fan({"power": power_val})
                try:
                    execution["tv"] = self._dispatch_tv(act, {})
                except AndroidTVError as exc:
                    execution["tv_error"] = exc.message
                try:
                    execution["ac"] = self._dispatch_ac(act, self.state["ac"])
                except (BroadlinkError, requests.RequestException) as exc:
                    execution["ac_error"] = str(exc)

            elif dev == "fan":
                fan = self.state["fan"]
                cmd: Dict[str, Any] = {}
                if act == "on":
                    fan["power"] = True
                    cmd = {"power": True}
                elif act == "off":
                    fan["power"] = False
                    cmd = {"power": False}
                elif act == "set_speed":
                    spd = max(1, min(6, int(params.get("speed", 3))))
                    fan["power"] = True
                    fan["speed"] = spd
                    cmd = {"power": True, "speed": spd}
                elif act == "speed_up":
                    fan["power"] = True
                    fan["speed"] = min(6, int(fan.get("speed", 3)) + 1)
                    cmd = {"power": True, "speedDelta": 1}
                elif act == "speed_down":
                    fan["power"] = True
                    fan["speed"] = max(1, int(fan.get("speed", 3)) - 1)
                    cmd = {"power": True, "speedDelta": -1}
                elif act == "sleep_on":
                    fan["power"] = True
                    fan["sleep"] = True
                    cmd = {"sleep": True}
                elif act == "sleep_off":
                    fan["sleep"] = False
                    cmd = {"sleep": False}
                elif act == "set_timer":
                    tcode = int(params.get("timer", 0))
                    fan["timer"] = tcode
                    cmd = {"timer": tcode}
                elif act == "led_on":
                    fan["led"] = True
                    cmd = {"led": True}
                elif act == "led_off":
                    fan["led"] = False
                    cmd = {"led": False}
                elif act == "led_brightness":
                    br = max(10, min(100, int(params.get("brightness", 80))))
                    fan["led"] = True
                    fan["brightness"] = br
                    cmd = {"led": True, "brightness": br}
                elif act == "status":
                    self.sync_atomberg_state()

                if cmd:
                    execution["fan"] = self._dispatch_fan(cmd)

            elif dev == "ac":
                ac = self.state["ac"]
                if act == "on":
                    ac["power"] = True
                elif act == "off":
                    ac["power"] = False
                elif act == "set_temp":
                    ac["power"] = True
                    ac["temperature"] = max(16, min(30, int(params.get("temperature", 24))))
                elif act == "temp_up":
                    ac["power"] = True
                    ac["temperature"] = min(30, int(ac.get("temperature", 24)) + 1)
                elif act == "temp_down":
                    ac["power"] = True
                    ac["temperature"] = max(16, int(ac.get("temperature", 24)) - 1)
                elif act == "set_mode":
                    ac["power"] = True
                    ac["mode"] = params.get("mode", "cool")
                if act != "status":
                    execution["ac"] = self._dispatch_ac(act, ac)

            elif dev == "tv":
                tv = self.state["tv"]
                if act == "on":
                    tv["power"] = True
                elif act == "off":
                    tv["power"] = False
                elif act == "mute":
                    tv["muted"] = True
                elif act == "unmute":
                    tv["muted"] = False
                elif act == "volume_up":
                    tv["power"] = True
                    tv["muted"] = False
                    tv["volume"] = min(100, int(tv.get("volume", 25)) + 5)
                elif act == "volume_down":
                    tv["power"] = True
                    tv["volume"] = max(0, int(tv.get("volume", 25)) - 5)
                elif act == "set_volume":
                    tv["power"] = True
                    tv["muted"] = False
                    tv["volume"] = max(0, min(100, int(params.get("volume", 25))))
                elif act == "channel_up":
                    tv["power"] = True
                    tv["channel"] = int(tv.get("channel", 101)) + 1
                elif act == "channel_down":
                    tv["power"] = True
                    tv["channel"] = max(1, int(tv.get("channel", 101)) - 1)
                elif act == "set_channel":
                    tv["power"] = True
                    tv["channel"] = max(1, int(params.get("channel", 101)))
                elif act == "open_app":
                    tv["power"] = True
                    tv["app"] = params.get("app", "YouTube")
                elif act in ("play_pause", "home", "back", "ok", "dpad_up", "dpad_down", "dpad_left", "dpad_right"):
                    tv["power"] = True

                if act != "status":
                    execution["tv"] = self._dispatch_tv(act, params)

        except AtombergError as exc:
            execution["ok"] = False
            execution["offline_error"] = exc.offline
            execution["error"] = exc.message
            if exc.offline:
                self.state["fan"]["online"] = False
        except AndroidTVError as exc:
            execution["ok"] = False
            execution["tv_error"] = exc.message
            execution["error"] = exc.message
        except (BroadlinkError, requests.RequestException) as exc:
            execution["ok"] = False
            execution["ac_error"] = str(exc)
            execution["error"] = str(exc)

        self._save_state()
        return execution

    def append_history(self, user_text: str, reply_text: str, intent: Dict[str, Any]) -> None:
        entry = {
            "time": datetime.now().strftime("%H:%M:%S"),
            "user": user_text,
            "reply": reply_text,
            "language": intent.get("language"),
            "device": intent.get("device"),
            "action": intent.get("action"),
        }
        hist = self.state.setdefault("history", [])
        hist.insert(0, entry)
        self.state["history"] = hist[:25]
        self._save_state()
