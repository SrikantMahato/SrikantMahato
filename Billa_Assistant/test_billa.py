"""Automated tests for Billa Smart Home Voice Assistant."""
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
if CURRENT_DIR not in sys.path:
    sys.path.insert(0, CURRENT_DIR)

import app as billa_app
from atomberg_client import AtombergError
from cert_utils import ensure_https_cert
from home_bridges import SmartHomeHub
from intent_parser import parse_intent


class TestBillaIntents(unittest.TestCase):
    def test_bhojpuri_roman_fan_on_and_speed(self):
        res = parse_intent("Billa pankha chalu kar da")
        self.assertTrue(res["wake_detected"])
        self.assertEqual(res["language"], "bhojpuri")
        self.assertEqual(res["device"], "fan")
        self.assertEqual(res["action"], "on")

        res2 = parse_intent("Billa pankha ke speed 4 kar da")
        self.assertEqual(res2["language"], "bhojpuri")
        self.assertEqual(res2["device"], "fan")
        self.assertEqual(res2["action"], "set_speed")
        self.assertEqual(res2["params"]["speed"], 4)

    def test_bhojpuri_devanagari(self):
        res = parse_intent("बिल्ला पंखा बंद कर द")
        self.assertTrue(res["wake_detected"])
        self.assertEqual(res["language"], "bhojpuri")
        self.assertEqual(res["device"], "fan")
        self.assertEqual(res["action"], "off")

        res2 = parse_intent("बिल्ला बत्ती बार द")
        self.assertEqual(res2["language"], "bhojpuri")
        self.assertEqual(res2["device"], "fan")
        self.assertEqual(res2["action"], "led_on")

    def test_hindi_commands(self):
        res = parse_intent("बिल्ला एसी 22 डिग्री कर दो")
        self.assertEqual(res["language"], "hindi")
        self.assertEqual(res["device"], "ac")
        self.assertEqual(res["action"], "set_temp")
        self.assertEqual(res["params"]["temperature"], 22)

        res2 = parse_intent("Billa TV par YouTube khol do")
        self.assertEqual(res2["language"], "hindi")
        self.assertEqual(res2["device"], "tv")
        self.assertEqual(res2["action"], "open_app")
        self.assertEqual(res2["params"]["app"], "YouTube")

    def test_english_commands(self):
        res = parse_intent("Hey Billa turn on the fan at speed 5")
        self.assertTrue(res["wake_detected"])
        self.assertEqual(res["language"], "english")
        self.assertEqual(res["device"], "fan")
        self.assertEqual(res["action"], "set_speed")
        self.assertEqual(res["params"]["speed"], 5)

        res2 = parse_intent("Billa turn off everything")
        self.assertEqual(res2["device"], "all")
        self.assertEqual(res2["action"], "off")

    def test_fan_timer_and_sleep(self):
        res = parse_intent("Billa fan me 6 ghanta ka timer laga do")
        self.assertEqual(res["device"], "fan")
        self.assertEqual(res["action"], "set_timer")
        self.assertEqual(res["params"]["timer"], 4)

        res2 = parse_intent("Billa pankha sleep mode on")
        self.assertEqual(res2["device"], "fan")
        self.assertEqual(res2["action"], "sleep_on")

    def test_tv_channel_and_volume(self):
        r1 = parse_intent("Billa TV channel change karo")
        self.assertEqual(r1["device"], "tv")
        self.assertEqual(r1["action"], "channel_up")

        r2 = parse_intent("बिल्ला चैनल 105 लगा द")
        self.assertEqual(r2["language"], "bhojpuri")
        self.assertEqual(r2["device"], "tv")
        self.assertEqual(r2["action"], "set_channel")
        self.assertEqual(r2["params"]["channel"], 105)

        r3 = parse_intent("Billa TV ki awaaz kam karo")
        self.assertEqual(r3["device"], "tv")
        self.assertEqual(r3["action"], "volume_down")

        r4 = parse_intent("Billa awaaz badha da")
        self.assertEqual(r4["language"], "bhojpuri")
        self.assertEqual(r4["device"], "tv")
        self.assertEqual(r4["action"], "volume_up")


class TestBillaServerAndAtomberg(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        cfg = os.path.join(self.tmpdir.name, "cfg.json")
        st = os.path.join(self.tmpdir.name, "st.json")
        self.orig_hub = billa_app.hub
        billa_app.hub = SmartHomeHub(config_path=cfg, state_path=st)
        billa_app.app.secret_key = billa_app.hub.get_session_secret()
        self.client = billa_app.app.test_client()
        # First-time setup: create account then login with mobile number
        reg_res = self.client.post("/api/auth/register", json={"name": "Tester", "mobile": "9876543210"})
        self.assertEqual(reg_res.status_code, 201)
        login_res = self.client.post("/api/auth/login", json={"mobile": "9876543210"})
        self.assertEqual(login_res.status_code, 200)

    def tearDown(self):
        billa_app.hub = self.orig_hub
        self.tmpdir.cleanup()

    def test_index_and_command_flow(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"BILLA", r.data)

        r2 = self.client.post("/api/command", json={"text": "Billa pankha chalu kar da"})
        self.assertEqual(r2.status_code, 200)
        payload = r2.get_json()
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["state"]["fan"]["power"])
        self.assertEqual(payload["intent"]["language"], "bhojpuri")
        self.assertIn("मालिक", payload["reply"])

        r3 = self.client.post("/api/command", json={"text": "Billa AC 23 pe kar da"})
        self.assertEqual(r3.status_code, 200)
        self.assertEqual(r3.get_json()["state"]["ac"]["temperature"], 23)
        self.assertTrue(r3.get_json()["state"]["ac"]["power"])

        r4 = self.client.post("/api/command", json={"text": "Billa TV mute kar da"})
        self.assertEqual(r4.status_code, 200)
        self.assertTrue(r4.get_json()["state"]["tv"]["muted"])

    def test_atomberg_503_offline_handling(self):
        billa_app.hub.config["atomberg"].update({
            "enabled": True,
            "api_key": "dummy_key",
            "refresh_token": "dummy_tok",
            "device_id": "fan123",
        })
        billa_app.hub.atomberg.update_credentials("dummy_key", "dummy_tok")

        with patch.object(
            billa_app.hub.atomberg,
            "send_command",
            side_effect=AtombergError("Offline", status_code=503, offline=True),
        ):
            r = self.client.post("/api/command", json={"text": "Billa pankha chalu kar da"})
            self.assertEqual(r.status_code, 200)
            data = r.get_json()
            self.assertFalse(data["execution"]["ok"])
            self.assertTrue(data["execution"]["offline_error"])
            self.assertIn("503", data["reply"])

    def test_android_tv_adb_dispatch(self):
        billa_app.hub.config["android_tv"].update({"enabled": True, "host": "192.168.1.55", "port": 5555})
        billa_app.hub.android_tv.configure("192.168.1.55", 5555)
        commands_sent = []

        def fake_shell(cmd):
            commands_sent.append(cmd)
            if "monkey" in cmd:
                return "Events injected: 1"
            return ""

        with patch.object(billa_app.hub.android_tv, "shell", side_effect=fake_shell):
            r1 = self.client.post("/api/command", json={"text": "Billa TV channel change karo"})
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(r1.get_json()["execution"]["tv"]["target"], "android_tv_adb")

            r2 = self.client.post("/api/command", json={"text": "बिल्ला चैनल 24 लगा द"})
            self.assertEqual(r2.status_code, 200)

            r3 = self.client.post("/api/command", json={"text": "Billa TV par JioCinema khol do"})
            self.assertEqual(r3.status_code, 200)
            self.assertEqual(r3.get_json()["state"]["tv"]["app"], "JioCinema")

            r4 = self.client.post("/api/command", json={"text": "Billa TV pause karo"})
            self.assertEqual(r4.status_code, 200)

        self.assertIn("input keyevent 166", commands_sent)  # channel_up
        self.assertIn("input keyevent 9 && input keyevent 11 && input keyevent 66", commands_sent)  # channel 24 + enter
        self.assertTrue(any("com.jio.media.ondemand" in c for c in commands_sent))
        self.assertIn("input keyevent 85", commands_sent)  # play_pause

    def test_broadlink_ac_dispatch(self):
        billa_app.hub.config["broadlink"].update({"enabled": True, "host": "192.168.1.60"})
        billa_app.hub.ir_client.codes = {"ac_22": "AQID"}
        with patch.object(billa_app.hub.ir_client, "send_slot", return_value=True) as mock_send:
            r = self.client.post("/api/command", json={"text": "Billa AC 22 degree pe kar da"})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.get_json()["execution"]["ac"]["target"], "broadlink_ir")
            mock_send.assert_called_once_with("ac_22", host="192.168.1.60")

    def test_mobile_account_signup_then_login_flow(self):
        # Manifest & Service Worker should load cleanly
        self.assertEqual(self.client.get("/manifest.json").status_code, 200)
        self.assertEqual(self.client.get("/sw.js").status_code, 200)
        self.assertEqual(self.client.get("/api/mobile/info").status_code, 200)

        # Logout and verify unauthenticated access redirects to /login and blocks API
        self.client.post("/api/auth/logout")
        home_r = self.client.get("/")
        self.assertEqual(home_r.status_code, 302)
        self.assertIn("/login", home_r.headers.get("Location", ""))
        login_page = self.client.get("/login")
        self.assertEqual(login_page.status_code, 200)
        self.assertIn(b"Create Account", login_page.data)
        self.assertEqual(self.client.post("/api/command", json={"text": "Billa fan on"}).status_code, 401)

        # Login with unregistered mobile number must fail until account is created
        bad_login = self.client.post("/api/auth/login", json={"mobile": "9123456789"})
        self.assertEqual(bad_login.status_code, 404)
        self.assertTrue(bad_login.get_json()["needs_register"])

        # Invalid mobile number rejected
        self.assertEqual(self.client.post("/api/auth/register", json={"mobile": "12345"}).status_code, 400)

        # Create account first (does NOT auto-login; requires explicit login next)
        reg = self.client.post("/api/auth/register", json={"name": "Bhai", "mobile": "+91 91234-56789"})
        self.assertEqual(reg.status_code, 201)
        self.assertEqual(reg.get_json()["user"]["mobile"], "9123456789")
        self.assertFalse(self.client.get("/api/auth/status").get_json()["authenticated"])

        # Duplicate registration rejected
        self.assertEqual(self.client.post("/api/auth/register", json={"mobile": "9123456789"}).status_code, 409)

        # Now login with mobile number only -> succeeds and unlocks dashboard
        ok_login = self.client.post("/api/auth/login", json={"mobile": "9123456789"})
        self.assertEqual(ok_login.status_code, 200)
        self.assertTrue(ok_login.get_json()["authenticated"])
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_https_cert_generation(self):
        cert = os.path.join(self.tmpdir.name, "c.pem")
        key = os.path.join(self.tmpdir.name, "k.pem")
        meta = os.path.join(self.tmpdir.name, "m.txt")
        c_out, k_out, ips = ensure_https_cert(cert, key, meta)
        self.assertTrue(os.path.exists(c_out))
        self.assertTrue(os.path.exists(k_out))
        self.assertIsInstance(ips, list)

    def test_trilingual_language_parity(self):
        cases = [
            # Bhojpuri (Roman & Devanagari)
            ("बिल्ला पंखा चालू करा", "bhojpuri", "fan", "on", "मालिक"),
            ("बिल्ला पंखा चालू कर दा", "bhojpuri", "fan", "on", "मालिक"),
            ("बिल्ला पंखा के स्पीड बढ़ा दा", "bhojpuri", "fan", "speed_up", "मालिक"),
            ("बिल्ला टीवी बंद कर दा", "bhojpuri", "tv", "off", "मालिक"),
            ("Billa TV ke awaaz badha da", "bhojpuri", "tv", "volume_up", "मालिक"),
            ("बिल्ला का हाल बा", "bhojpuri", "assistant", "greet", "प्रणाम मालिक"),
            # Hindi (Roman & Devanagari)
            ("बिल्ला पंखा चालू करो", "hindi", "fan", "on", "चालू कर दिया है"),
            ("बिल्ला एसी 25 डिग्री कर दो", "hindi", "ac", "set_temp", "डिग्री सेट कर दिया है"),
            ("Billa pankha thoda tez karo", "hindi", "fan", "speed_up", "स्पीड"),
            # English
            ("Hey Billa turn on the TV", "english", "tv", "on", "TV is now ON"),
            ("Billa set AC to 21", "english", "ac", "set_temp", "21°C"),
            ("Billa increase fan speed", "english", "fan", "speed_up", "Fan speed set to"),
        ]
        for text, exp_lang, exp_dev, exp_act, exp_reply_sub in cases:
            r = self.client.post("/api/command", json={"text": text})
            self.assertEqual(r.status_code, 200, text)
            data = r.get_json()
            self.assertEqual(data["intent"]["language"], exp_lang, f"Lang mismatch for: {text} -> {data}")
            self.assertEqual(data["intent"]["device"], exp_dev, f"Dev mismatch for: {text} -> {data}")
            self.assertEqual(data["intent"]["action"], exp_act, f"Act mismatch for: {text} -> {data}")
            self.assertIn(exp_reply_sub, data["reply"], f"Reply mismatch for: {text} -> {data['reply']}")

        # Verify wake-only remembers last spoken language (after Bhojpuri command -> Bhojpuri wake reply)
        self.client.post("/api/command", json={"text": "बिल्ला पंखा चालू करा"})
        wake_bho = self.client.post("/api/command", json={"text": "बिल्ला"}).get_json()
        self.assertEqual(wake_bho["intent"]["language"], "bhojpuri")
        self.assertIn("हाँ मालिक? बोलिए!", wake_bho["reply"])

    def test_stt_resilience_alternatives_and_context(self):
        # 1. Top-5 STT alternatives rescue misheard primary transcript
        r_alt = self.client.post(
            "/api/command",
            json={
                "text": "पीला पंखा",
                "alternatives": ["पीला पंखा", "बिल्ला पंखा चालू करा"],
            },
        ).get_json()
        self.assertEqual(r_alt["intent"]["device"], "fan")
        self.assertEqual(r_alt["intent"]["action"], "on")
        self.assertEqual(r_alt["intent"]["language"], "bhojpuri")

        # 2. Chrome hi-IN Devanagari English numbers & STT spellings
        r_fan = self.client.post("/api/command", json={"text": "बिल्ला फेन स्पीड फोर कर दो"}).get_json()
        self.assertEqual(r_fan["intent"]["device"], "fan")
        self.assertEqual(r_fan["intent"]["action"], "set_speed")
        self.assertEqual(r_fan["state"]["fan"]["speed"], 4)

        r_ac = self.client.post("/api/command", json={"text": "बिल्ला ऐसी ट्वेंटी फोर पे कर दा"}).get_json()
        self.assertEqual(r_ac["intent"]["device"], "ac")
        self.assertEqual(r_ac["state"]["ac"]["temperature"], 24)

        r_tv = self.client.post("/api/command", json={"text": "बिल्ला टी वी म्यूट कर दा"}).get_json()
        self.assertEqual(r_tv["intent"]["device"], "tv")
        self.assertTrue(r_tv["state"]["tv"]["muted"])

        # 3. Context follow-up ("thoda badha do" after TV applies to TV volume_up!)
        r_ctx = self.client.post("/api/command", json={"text": "थोड़ा बढ़ा दो"}).get_json()
        self.assertEqual(r_ctx["intent"]["device"], "tv")
        self.assertEqual(r_ctx["intent"]["action"], "volume_up")

        # 4. Hindi verb "कर दो" must NOT be mistaken for number 2
        r_on = self.client.post("/api/command", json={"text": "बिल्ला पंखा चालू कर दो"}).get_json()
        self.assertEqual(r_on["intent"]["device"], "fan")
        self.assertEqual(r_on["intent"]["action"], "on")
        r_sp2 = self.client.post("/api/command", json={"text": "बिल्ला पंखा स्पीड दो पर कर दो"}).get_json()
        self.assertEqual(r_sp2["intent"]["device"], "fan")
        self.assertEqual(r_sp2["intent"]["action"], "set_speed")
        self.assertEqual(r_sp2["intent"]["params"]["speed"], 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
