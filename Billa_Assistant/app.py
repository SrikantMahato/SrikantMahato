"""
Billa - Multilingual Smart Home Voice Assistant (Hindi, English & Bhojpuri)
Controls Atomberg Smart Fan (Cloud API), Android TV (Direct Wi-Fi ADB),
and AC / IR Appliances (Broadlink IR Blaster + Home Assistant + Webhooks).
Mobile-first auth: Create Account first -> Login with Mobile Number.
"""
from __future__ import annotations

import os
import sys
from functools import wraps

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
if CURRENT_DIR not in sys.path:
    sys.path.insert(0, CURRENT_DIR)

from flask import Flask, jsonify, redirect, render_template, request, send_from_directory, session, url_for

from android_tv_client import AndroidTVError, scan_lan_android_tvs
from atomberg_client import AtombergError
from cert_utils import ensure_https_cert, get_lan_ipv4_addresses
from home_bridges import SmartHomeHub
from intent_parser import build_reply, parse_best_intent
from ir_ac_client import BroadlinkError


STATIC_DIR = os.path.join(CURRENT_DIR, "static")
app = Flask(
    __name__,
    template_folder=os.path.join(CURRENT_DIR, "templates"),
    static_folder=STATIC_DIR,
)
hub = SmartHomeHub()
app.secret_key = hub.get_session_secret()
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"


def _current_user():
    user = session.get("billa_user")
    if isinstance(user, dict) and user.get("mobile"):
        # Verify user still exists in registered accounts
        if hub.find_user(user["mobile"]):
            return user
        session.pop("billa_user", None)
    return None


def _is_authenticated() -> bool:
    return _current_user() is not None


def require_auth(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not _is_authenticated():
            return jsonify({"ok": False, "auth_required": True, "error": "Please login with your mobile number"}), 401
        return fn(*args, **kwargs)
    return wrapper


@app.route("/")
def index():
    if not _is_authenticated():
        return redirect(url_for("login_page"))
    return render_template("index.html")


@app.route("/login")
def login_page():
    if _is_authenticated():
        return redirect(url_for("index"))
    return render_template("login.html", has_accounts=hub.has_accounts())


@app.route("/manifest.json")
def pwa_manifest():
    return send_from_directory(STATIC_DIR, "manifest.json", mimetype="application/manifest+json")


@app.route("/sw.js")
def pwa_sw():
    return send_from_directory(STATIC_DIR, "sw.js", mimetype="application/javascript")


@app.route("/api/auth/status", methods=["GET"])
def api_auth_status():
    user = _current_user()
    return jsonify({
        "ok": True,
        "authenticated": user is not None,
        "has_accounts": hub.has_accounts(),
        "user": user,
    })


@app.route("/api/auth/register", methods=["POST"])
def api_auth_register():
    data = request.get_json(silent=True) or {}
    mobile = str(data.get("mobile") or "")
    name = str(data.get("name") or "")
    ok, msg, user = hub.register_user(mobile=mobile, name=name)
    if not ok:
        status = 409 if "pehle se registered" in msg else 400
        return jsonify({"ok": False, "error": msg}), status
    # Do not auto-login: user explicitly logs in after creating account
    return jsonify({
        "ok": True,
        "message": msg,
        "user": user,
        "has_accounts": hub.has_accounts(),
    }), 201


@app.route("/api/auth/login", methods=["POST"])
def api_auth_login():
    data = request.get_json(silent=True) or {}
    mobile = str(data.get("mobile") or "")
    ok, msg, user = hub.authenticate_mobile(mobile)
    if not ok:
        status = 404 if "account nahi mila" in msg else 400
        return jsonify({"ok": False, "error": msg, "needs_register": status == 404}), status
    session["billa_user"] = user
    session.permanent = True
    return jsonify({"ok": True, "authenticated": True, "message": msg, "user": user})


@app.route("/api/auth/logout", methods=["POST"])
def api_auth_logout():
    session.pop("billa_user", None)
    return jsonify({"ok": True, "authenticated": False})


@app.route("/api/state", methods=["GET"])
def api_state():
    user = _current_user()
    if not user:
        return jsonify({
            "ok": True,
            "authenticated": False,
            "has_accounts": hub.has_accounts(),
        })
    return jsonify({
        "ok": True,
        "authenticated": True,
        "user": user,
        "state": hub.state,
        "config": hub.get_public_config(),
    })


@app.route("/api/mobile/info", methods=["GET"])
@require_auth
def api_mobile_info():
    port = int(os.environ.get("BILLA_PORT", "5055"))
    ssl_on = os.environ.get("BILLA_SSL", "1") != "0"
    scheme = "https" if ssl_on else "http"
    ips = get_lan_ipv4_addresses()
    urls = [f"{scheme}://{ip}:{port}" for ip in ips]
    return jsonify({
        "ok": True,
        "scheme": scheme,
        "port": port,
        "lan_ips": ips,
        "lan_urls": urls,
        "ssl_enabled": ssl_on,
    })


@app.route("/api/command", methods=["POST"])
@require_auth
def api_command():
    data = request.get_json(silent=True) or {}
    text = str(data.get("text") or "").strip()
    alternatives = data.get("alternatives")
    candidates = [str(x).strip() for x in alternatives if str(x).strip()] if isinstance(alternatives, list) else []
    if text and text not in candidates:
        candidates.insert(0, text)
    if not candidates:
        return jsonify({"ok": False, "error": "Empty command text"}), 400

    reply_lang = str(data.get("reply_lang") or hub.config.get("reply_lang") or "auto")
    last_device = str(session.get("last_device") or "")
    intent = parse_best_intent(candidates, forced_lang=reply_lang, last_device=last_device)
    if reply_lang == "auto":
        if intent.get("device") == "assistant" and intent.get("action") == "wake" and session.get("last_lang"):
            intent["language"] = session["last_lang"]
        elif intent.get("action") != "wake":
            session["last_lang"] = intent.get("language")
    if intent.get("device") in ("fan", "ac", "tv"):
        session["last_device"] = intent.get("device")
    execution = hub.execute_intent(intent)
    reply_text, tts_lang = build_reply(intent, hub.state, extra=execution)
    hub.append_history(intent.get("raw_text") or candidates[0], reply_text, intent)

    return jsonify({
        "ok": True,
        "intent": intent,
        "execution": execution,
        "reply": reply_text,
        "tts_lang": tts_lang,
        "state": hub.state,
    })


@app.route("/api/device/control", methods=["POST"])
@require_auth
def api_device_control():
    data = request.get_json(silent=True) or {}
    device = str(data.get("device") or "")
    action = str(data.get("action") or "")
    params = data.get("params") or {}
    reply_lang = str(data.get("reply_lang") or hub.config.get("reply_lang") or "auto")

    if not device or not action:
        return jsonify({"ok": False, "error": "Missing device or action"}), 400

    intent = {
        "raw_text": f"[UI] {device}:{action}",
        "command_text": f"{device} {action}",
        "wake_detected": False,
        "language": "english" if reply_lang == "auto" else reply_lang,
        "device": device,
        "action": action,
        "params": params,
    }
    execution = hub.execute_intent(intent)
    reply_text, tts_lang = build_reply(intent, hub.state, extra=execution)

    return jsonify({
        "ok": execution.get("ok", True),
        "execution": execution,
        "reply": reply_text,
        "tts_lang": tts_lang,
        "state": hub.state,
    })


@app.route("/api/atomberg/sync", methods=["POST"])
@require_auth
def api_atomberg_sync():
    try:
        fan = hub.sync_atomberg_state()
        return jsonify({"ok": True, "fan": fan, "state": hub.state})
    except AtombergError as exc:
        return jsonify({"ok": False, "error": exc.message, "offline": exc.offline}), exc.status_code or 400


@app.route("/api/config/atomberg", methods=["POST"])
@require_auth
def api_config_atomberg():
    data = request.get_json(silent=True) or {}
    api_key = str(data.get("api_key") or "")
    refresh_token = str(data.get("refresh_token") or "")
    device_id = str(data.get("device_id") or "")
    enabled = bool(data.get("enabled", True))
    try:
        result = hub.configure_atomberg(api_key, refresh_token, device_id=device_id, enabled=enabled)
        return jsonify({"ok": True, "result": result, "config": hub.get_public_config(), "state": hub.state})
    except AtombergError as exc:
        return jsonify({"ok": False, "error": exc.message, "offline": exc.offline}), exc.status_code or 400


@app.route("/api/tv/scan", methods=["GET"])
@require_auth
def api_tv_scan():
    devices = scan_lan_android_tvs(port=5555)
    return jsonify({"ok": True, "devices": devices})


@app.route("/api/config/android_tv", methods=["POST"])
@require_auth
def api_config_android_tv():
    data = request.get_json(silent=True) or {}
    host = str(data.get("host") or "").strip()
    port = int(data.get("port") or 5555)
    enabled = bool(data.get("enabled", True))
    try:
        result = hub.configure_android_tv(host=host, port=port, enabled=enabled)
        return jsonify({"ok": True, "result": result, "config": hub.get_public_config(), "state": hub.state})
    except AndroidTVError as exc:
        return jsonify({"ok": False, "error": exc.message}), 400


@app.route("/api/ir/discover", methods=["GET"])
@require_auth
def api_ir_discover():
    try:
        devs = hub.ir_client.discover_devices()
        return jsonify({"ok": True, "devices": devs})
    except BroadlinkError as exc:
        return jsonify({"ok": False, "error": exc.message}), 400


@app.route("/api/config/broadlink", methods=["POST"])
@require_auth
def api_config_broadlink():
    data = request.get_json(silent=True) or {}
    host = str(data.get("host") or "")
    enabled = bool(data.get("enabled", True))
    res = hub.configure_broadlink(host=host, enabled=enabled)
    return jsonify({"ok": True, "result": res, "config": hub.get_public_config(), "state": hub.state})


@app.route("/api/ir/learn", methods=["POST"])
@require_auth
def api_ir_learn():
    data = request.get_json(silent=True) or {}
    slot = str(data.get("slot") or "").strip()
    host = str(data.get("host") or hub.config.get("broadlink", {}).get("host") or "").strip()
    if not slot:
        return jsonify({"ok": False, "error": "Missing IR slot name"}), 400
    try:
        saved = hub.ir_client.learn_code(slot_name=slot, host=host)
        return jsonify({"ok": True, "slot": saved, "slots": hub.ir_client.list_learned_keys()})
    except BroadlinkError as exc:
        return jsonify({"ok": False, "error": exc.message}), 400


@app.route("/api/config/preferences", methods=["POST"])
@require_auth
def api_config_preferences():
    data = request.get_json(silent=True) or {}
    cfg = hub.update_preferences(data)
    return jsonify({"ok": True, "config": cfg, "state": hub.state})


if __name__ == "__main__":
    host = os.environ.get("BILLA_HOST", "0.0.0.0")
    port = int(os.environ.get("BILLA_PORT", "5055"))
    use_ssl = os.environ.get("BILLA_SSL", "1") != "0"

    if use_ssl:
        cert_file, key_file, lan_ips = ensure_https_cert()
        print(f"Billa HTTPS Local  : https://127.0.0.1:{port}")
        for ip in lan_ips:
            print(f"Billa HTTPS Mobile : https://{ip}:{port}")
        app.run(host=host, port=port, debug=False, ssl_context=(cert_file, key_file))
    else:
        lan_ips = get_lan_ipv4_addresses()
        print(f"Billa HTTP Local   : http://127.0.0.1:{port}")
        for ip in lan_ips:
            print(f"Billa HTTP LAN     : http://{ip}:{port}")
        app.run(host=host, port=port, debug=False)
