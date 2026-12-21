"""
Trilingual (Hindi, English, Bhojpuri) intent parser and response generator for Billa.
Handles both Devanagari and Romanized (Hinglish/Bhojpuri) speech-to-text transcripts.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple


# Wake words and common speech-recognition variants of "Billa"
WAKE_WORDS_LATIN = (
    "hey billa",
    "oye billa",
    "are billa",
    "arre billa",
    "sun billa",
    "suno billa",
    "hello billa",
    "hi billa",
    "ok billa",
    "billa bhai",
    "billa ji",
    "billa babu",
    "billa",
    "bila",
    "beela",
    "villa",
    "bella",
)

WAKE_WORDS_DEV = (
    "हे बिल्ला",
    "अरे बिल्ला",
    "ओए बिल्ला",
    "सुन बिल्ला",
    "सुनो बिल्ला",
    "बिल्ला भाई",
    "बिल्ला जी",
    "बिल्ला",
    "बिला",
    "बीला",
    "बिल्लू",
    "वीला",
)

BHOJPURI_MARKERS = {
    "ba", "baa", "baate", "bate", "bara", "bada", "baani", "bani", "chalat", "bajat",
    "ka", "kaa", "kaisan", "kaise ba", "ka haal", "haal ba",
    "rauwa", "raura", "hamar", "tohar", "hamra", "tohra",
    "kara", "kar da", "karda", "kardi", "kar di", "da", "deha", "diha",
    "chala da", "chalawa", "chalu kar da", "chalu kara", "band kar da", "band kara",
    "bujha", "bujha da", "buta", "buta da", "bar da", "suta", "suta da",
    "badha da", "ghata da", "kam kar da", "tej kar da", "laga da", "khol da", "badal da",
    "sagri", "sagre", "sabh", "sabhe", "tanik", "tani", "maalik", "malik", "bhaiya", "babu",
    "ke speed", "ke awaaz", "ke awaz", "ke light", "ke batti", "ke channel", "ke volume",
    "बा", "बाटे", "बाड़", "बाड़े", "बाड़ी", "बानी", "चलत", "बजत",
    "का", "कइसन", "का हाल", "रउआ", "रउरा", "हमर", "हमार", "तोहर", "तोहार", "हमरा", "तोहरा",
    "करा", "कर द", "कर दा", "कर दी", "करद", "द", "दा", "दी",
    "चला द", "चला दा", "चालू कर द", "चालू कर दा", "चालू करा",
    "बंद कर द", "बंद कर दा", "बंद करा", "लगा द", "लगा दा",
    "बदल द", "बदल दा", "बदला", "खोल द", "खोल दा",
    "बुझा", "बुझा द", "बुझा दा", "बुता", "बुता द", "बुता दा",
    "बार द", "बार दा", "सुता द", "सुता दा",
    "बढ़ा द", "बढ़ा दा", "घटा द", "घटा दा", "कम कर द", "कम कर दा", "तेज कर द", "तेज कर दा",
    "सगरी", "सगरे", "तनिक", "तनी", "मालिक",
    "के स्पीड", "के आवाज", "के लाइट", "के बत्ती", "के चैनल", "के वॉल्यूम",
    "पंखा के", "टीवी के", "एसी के", "बत्ती के",
}

HINDI_MARKERS = {
    "hai", "hain", "karo", "kariye", "kijiye", "kar do", "kardo",
    "chalao", "chala do", "chalu", "band", "band karo", "band kar do",
    "badhao", "badha do", "kam karo", "kam kar do", "ghatao", "jalao",
    "jala do", "khol do", "kholo", "laga do", "lagao", "par", "pe",
    "pankha", "batti", "bijli", "awaaz", "awaz", "thoda", "mein",
    "dhanyawad", "shukriya", "namaste", "kaise ho", "kya",
    "है", "हैं", "करो", "करिए", "कीजिए", "कर दो", "चलाओ", "कर दीजिए",
    "चला दो", "बंद करो", "बढ़ाओ", "कम करो", "घटाओ", "जलाओ", "बदल दो", "लगा दो", "खोल दो",
    "पंखा", "बत्ती", "आवाज", "नमस्ते", "कैसे हो", "क्या", "मेरा", "थोड़ा",
}

WORD_NUMBERS: Dict[str, int] = {
    # English
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
    "twenty": 20, "twenty one": 21, "twenty two": 22, "twenty three": 23,
    "twenty four": 24, "twenty five": 25, "twenty six": 26,
    "twenty seven": 27, "twenty eight": 28, "twenty nine": 29, "thirty": 30,
    # Roman Hindi / Bhojpuri
    "ek": 1, "do": 2, "du": 2, "doo": 2, "teen": 3, "tin": 3,
    "char": 4, "chaar": 4, "panch": 5, "paanch": 5,
    "chhah": 6, "chhe": 6, "che": 6, "chha": 6,
    "saat": 7, "sat": 7, "aath": 8, "nau": 9, "das": 10,
    "solah": 16, "satrah": 17, "atharah": 18, "unnis": 19,
    "bees": 20, "ikkees": 21, "baees": 22, "teees": 23, "teis": 23,
    "chaubees": 24, "chaubis": 24, "pachchees": 25, "pachis": 25,
    "chhabbees": 26, "chhabis": 26, "sattaees": 27, "satais": 27,
    "atthaees": 28, "athais": 28, "untees": 29, "untis": 29, "tees": 30,
    # Devanagari
    "शून्य": 0, "एक": 1, "दो": 2, "दु": 2, "दू": 2, "तीन": 3, "चार": 4,
    "पांच": 5, "पाँच": 5, "छह": 6, "छः": 6, "छे": 6, "सात": 7,
    "आठ": 8, "नौ": 9, "दस": 10, "सोलह": 16, "सत्रह": 17, "अठारह": 18,
    "उन्नीस": 19, "बीस": 20, "इक्कीस": 21, "बाईस": 22, "तेईस": 23,
    "चौबीस": 24, "पच्चीस": 25, "छब्बीस": 26, "सत्ताईस": 27,
    "अट्ठाईस": 28, "उनतीस": 29, "तीस": 30,
    # Devanagari English numbers (common in Chrome hi-IN voice recognition)
    "ज़ीरो": 0, "जीरो": 0, "वन": 1, "टू": 2, "थ्री": 3, "फोर": 4, "फ़ोर": 4,
    "फाइव": 5, "फ़ाइव": 5, "सिक्स": 6, "सेवन": 7, "एट": 8, "नाइन": 9, "टेन": 10,
    "सिक्स्टीन": 16, "सेवेंटीन": 17, "एटीन": 18, "नाइनटीन": 19,
    "ट्वेंटी": 20, "ट्वेंटी वन": 21, "ट्वेंटी टू": 22, "ट्वेंटी थ्री": 23,
    "ट्वेंटी फोर": 24, "ट्वेंटी फाइव": 25, "ट्वेंटी सिक्स": 26,
    "ट्वेंटी सेवन": 27, "ट्वेंटी एट": 28, "ट्वेंटी नाइन": 29, "थर्टी": 30,
}


def has_wake_word(text: str) -> Tuple[bool, str]:
    """Detect and strip a Billa wake word from a transcript."""
    raw = (text or "").strip()
    if not raw:
        return False, ""

    lowered = raw.lower()
    for w in sorted(WAKE_WORDS_LATIN, key=len, reverse=True):
        m = re.match(rf"^(?:[\s,.:;!?]*){re.escape(w)}(?:[\s,.:;!?]+|$)", lowered)
        if m:
            remainder = raw[m.end():].strip(" ,.:;!?-")
            return True, remainder

    for w in sorted(WAKE_WORDS_DEV, key=len, reverse=True):
        if raw.startswith(w):
            remainder = raw[len(w):].strip(" ,.:;!?।-")
            return True, remainder

    # Check if wake word appears anywhere cleanly as whole word
    for w in ("billa", "बिल्ला"):
        idx = lowered.find(w)
        if idx != -1:
            before_ok = idx == 0 or not lowered[idx - 1].isalnum()
            after_idx = idx + len(w)
            after_ok = after_idx == len(lowered) or not lowered[after_idx].isalnum()
            if before_ok and after_ok:
                cleaned = (raw[:idx] + " " + raw[after_idx:]).strip(" ,.:;!?।-")
                cleaned = re.sub(r"^(?:hey|oye|are|arre|sun|suno|हे|अरे|ओए|सुन|सुनो)\s+", "", cleaned, flags=re.I)
                return True, cleaned.strip()

    return False, raw


def detect_language(text: str, forced: str = "auto") -> str:
    """Detect whether the transcript is Bhojpuri, Hindi, or English."""
    if forced in ("bhojpuri", "hindi", "english"):
        return forced

    lowered = (text or "").lower()
    tokens = set(re.findall(r"[\w\u0900-\u097F]+", lowered))

    bho_score = 0
    for marker in BHOJPURI_MARKERS:
        if " " in marker:
            if re.search(rf"(?<![\w\u0900-\u097F]){re.escape(marker)}(?![\w\u0900-\u097F])", lowered):
                bho_score += 2
        elif marker in tokens:
            bho_score += 1

    # Strong Bhojpuri endings / patterns (any single unambiguous match = bhojpuri)
    if re.search(
        r"\b(kar\s*da|kar\s*di|kara|laga\s*da|chala\s*da|badha\s*da|ghata\s*da|kam\s*kar\s*da|badal\s*da|khol\s*da|bujha\s*da|buta\s*da|bar\s*da|suta\s*da|ba|baa|baate|bate|bara|baani|ka\s+haal|kaisan|rauwa|raura|hamar|tohar|chalat|sagri|sagre|tanik|tani)\b",
        lowered,
    ):
        bho_score += 3
    if re.search(
        r"(?<![\w\u0900-\u097F])(करा|कर\s*द|कर\s*दा|कर\s*दी|चला\s*द|चला\s*दा|लगा\s*द|लगा\s*दा|बदल\s*द|बदल\s*दा|खोल\s*द|खोल\s*दा|बुझा|बुझा\s*द|बुझा\s*दा|बुता|बुता\s*द|बुता\s*दा|बार\s*द|बार\s*दा|बढ़ा\s*द|बढ़ा\s*दा|घटा\s*द|घटा\s*दा|कम\s*कर\s*द|कम\s*कर\s*दा|तेज\s*कर\s*द|तेज\s*कर\s*दा|बा|बाटे|बाड़|बाड़े|बाड़ी|बानी|रउआ|रउरा|कइसन|का\s+हाल|हमार|तोहार|चलत|सगरी|सगरे|तनिक|तनी)(?![\w\u0900-\u097F])",
        text,
    ):
        bho_score += 3

    if bho_score >= 2:
        return "bhojpuri"

    has_devanagari = bool(re.search(r"[\u0900-\u097F]", text))
    hin_score = 0
    for m in HINDI_MARKERS:
        if " " in m:
            if re.search(rf"(?<![\w\u0900-\u097F]){re.escape(m)}(?![\w\u0900-\u097F])", lowered):
                hin_score += 2
        elif m in tokens:
            hin_score += 1
    if has_devanagari or hin_score >= 1:
        return "hindi"

    return "english"


def extract_number(text: str) -> Optional[int]:
    """Extract numeric parameter from digits or Hindi/English/Bhojpuri number words."""
    m = re.search(r"\b(\d{1,3})\b", text)
    if m:
        return int(m.group(1))

    lowered = text.lower()
    # Ignore Hindi auxiliary verb "do / दो" ("कर दो", "बढ़ा दो", etc.) so it isn't parsed as number 2
    lowered = re.sub(
        r"\b(?:kar|chala|badha|ghata|kam|tez|laga|jala|khol|bujha|badal|rok|hata|de)\s+do\b",
        "",
        lowered,
    )
    lowered = re.sub(
        r"(?:कर|चला|बढ़ा|बढ़ा|घटा|लगा|जला|खोल|बुझा|बदल|रोक|हटा|दे)\s+दो(?![\w\u0900-\u097F])",
        "",
        lowered,
    )
    # Multi-word numbers first
    for word, val in sorted(WORD_NUMBERS.items(), key=lambda kv: len(kv[0]), reverse=True):
        if re.search(rf"(?<![\w\u0900-\u097F]){re.escape(word)}(?![\w\u0900-\u097F])", lowered):
            return val
    return None


def _contains_any(text: str, terms: Tuple[str, ...]) -> bool:
    lowered = text.lower()
    for term in terms:
        if re.search(rf"(?<![\w\u0900-\u097F]){re.escape(term)}(?![\w\u0900-\u097F])", lowered):
            return True
    return False


def parse_intent(raw_text: str, forced_lang: str = "auto", last_device: str = "") -> Dict[str, Any]:
    """Parse trilingual voice command into structured device intent."""
    woke, command_text = has_wake_word(raw_text)
    if not command_text and woke:
        lang = detect_language(raw_text, forced_lang)
        return {
            "raw_text": raw_text,
            "command_text": "",
            "wake_detected": True,
            "language": lang,
            "device": "assistant",
            "action": "wake",
            "params": {},
        }

    text = command_text or raw_text.strip()
    lang = detect_language(raw_text, forced_lang)
    num = extract_number(text)

    # Device keyword detection (including common Chrome hi-IN STT variations)
    fan_terms = (
        "fan", "ceiling fan", "ceiling", "atomberg", "pankha", "pankhaa", "breeze",
        "पंखा", "पंख", "फैन", "फेन", "सीलिंग फैन", "पंखवा", "हवा", "बयार",
    )
    led_terms = (
        "led", "fan light", "fan led", "batti", "light", "bulb",
        "लाइट", "बत्ती", "एलईडी", "रोशनी", "रौशनी",
    )
    ac_terms = (
        "ac", "a.c", "a c", "air conditioner", "aircon", "temp", "temperature",
        "degree", "cooling", "aisi", "एसी", "ऐसी", "ए सी", "ए.सी", "तापमान", "डिग्री", "कूलिंग",
    )
    tv_terms = (
        "tv", "t.v", "t v", "television", "smart tv", "android tv", "channel",
        "youtube", "netflix", "prime", "hotstar", "jiocinema", "spotify",
        "volume", "awaaz", "awaz", "mute", "unmute", "pause", "play",
        "टीवी", "टी वी", "टी.वी", "टीबी", "टेलीविजन", "टेलिविजन", "चैनल",
        "आवाज", "वॉल्यूम", "म्यूट", "यूट्यूब", "नेटफ्लिक्स", "हॉटस्टार", "प्राइम", "जियोसिनेमा",
    )
    all_terms = (
        "all", "everything", "sab", "sabhi", "sab kuch", "sabh", "sagri", "sagre",
        "सब", "सभी", "सभ", "सगरी", "सगरे", "सब कुछ",
    )

    is_fan = _contains_any(text, fan_terms)
    is_led = _contains_any(text, led_terms)
    is_ac = _contains_any(text, ac_terms)
    is_tv = _contains_any(text, tv_terms)
    is_all = _contains_any(text, all_terms)

    # Action keywords (English + Hindi + Bhojpuri)
    on_terms = (
        "on", "turn on", "switch on", "power on", "start", "enable", "open",
        "chalu", "chalao", "chala", "chala da", "chalu kar", "chalu karo", "chalu kara",
        "on kar", "on karo", "on kara", "on kar da", "laga", "laga da", "lagao",
        "jala", "jalao", "jala da", "bar", "bar da", "khol", "kholo", "khol da",
        "ऑन", "चालू", "चला", "चलाओ", "चला द", "चला दा",
        "लगा", "लगा द", "लगा दा", "लगाओ",
        "जला", "जलाओ", "जला द", "जला दा", "बार", "बार द", "बार दा", "खोल", "खोलो", "खोल द", "खोल दा",
    )
    off_terms = (
        "off", "turn off", "switch off", "power off", "stop", "disable", "close",
        "band", "band kar", "band karo", "band kara", "band kar da", "band kardi",
        "off kar", "off karo", "off kara", "off kar da",
        "bujha", "bujhao", "bujha da", "buta", "butao", "buta da", "suta", "suta da",
        "बंद", "ऑफ", "बुझा", "बुझाओ", "बुझा द", "बुझा दा", "बुता", "बुता द", "बुता दा", "सुता", "सुता द", "सुता दा",
    )
    up_terms = (
        "increase", "up", "high", "higher", "fast", "faster", "max", "maximum", "full",
        "tez", "tej", "badha", "badhao", "badha da", "badhai", "upar", "zyada", "jyada",
        "तेज", "बढ़ा", "बढ़ाओ", "बढ़ा द", "बढ़ा दा", "ज्यादा", "ऊपर", "फुल", "मैक्स", "बढ़ा", "बढ़ा द", "बढ़ा दा",
    )
    down_terms = (
        "decrease", "down", "low", "lower", "slow", "slower", "min", "minimum",
        "kam", "dhima", "dheema", "dheere", "dhire", "ghata", "ghatao", "ghata da",
        "niche", "kam kar", "kam karo", "kam kara", "kam kar da",
        "कम", "धीमा", "धीरे", "घटा", "घटाओ", "घटा द", "घटा दा", "नीचे", "स्लो",
    )
    sleep_terms = ("sleep", "night mode", "night", "sone", "sut", "sute", "नींद", "स्लीप", "नाइट")
    timer_terms = ("timer", "ghanta", "ghante", "hour", "hours", "टाइमर", "घंटा", "घंटे")
    mute_terms = ("mute", "chup", "shant", "म्यूट", "चुप", "शांत")
    unmute_terms = ("unmute", "bol", "आवाज चालू", "अनम्यूट")
    status_terms = (
        "status", "state", "haal", "check", "batao", "bata", "btai", "kitna", "chal raha",
        "chalat ba", "chalu hai", "chalu ba", "स्टेटस", "बता", "बताओ", "कितना", "चालू बा", "चलत बा",
    )
    greet_terms = (
        "hello", "hi", "namaste", "pranam", "pranaam", "good morning", "good evening",
        "ka haal ba", "kaisan", "kaise ho", "how are you", "who are you", "kaun ho",
        "नमस्ते", "प्रणाम", "का हाल बा", "कइसन", "कैसे हो", "कौन हो",
    )
    time_terms = ("time", "samay", "baje", "baja", "समय", "टाइम", "बजे", "बजा")

    has_on = _contains_any(text, on_terms)
    has_off = _contains_any(text, off_terms)
    has_up = _contains_any(text, up_terms)
    has_down = _contains_any(text, down_terms)
    has_sleep = _contains_any(text, sleep_terms)
    has_timer = _contains_any(text, timer_terms)
    has_mute = _contains_any(text, mute_terms)
    has_unmute = _contains_any(text, unmute_terms)
    has_status = _contains_any(text, status_terms)
    has_greet = _contains_any(text, greet_terms)
    has_time = _contains_any(text, time_terms)

    # 1. ALL devices command
    if is_all and (has_on or has_off):
        return {
            "raw_text": raw_text,
            "command_text": text,
            "wake_detected": woke,
            "language": lang,
            "device": "all",
            "action": "off" if has_off else "on",
            "params": {},
        }

    # 2. Fan LED Light (check before generic fan if LED/light explicitly mentioned)
    if is_led and not is_ac and not is_tv:
        if num is not None and ("bright" in text.lower() or "ब्राइट" in text or num >= 10):
            return {
                "raw_text": raw_text,
                "command_text": text,
                "wake_detected": woke,
                "language": lang,
                "device": "fan",
                "action": "led_brightness",
                "params": {"brightness": max(10, min(100, num))},
            }
        if has_off:
            return {
                "raw_text": raw_text,
                "command_text": text,
                "wake_detected": woke,
                "language": lang,
                "device": "fan",
                "action": "led_off",
                "params": {},
            }
        if has_on or not has_status:
            return {
                "raw_text": raw_text,
                "command_text": text,
                "wake_detected": woke,
                "language": lang,
                "device": "fan",
                "action": "led_on",
                "params": {},
            }

    # 3. AC Control
    if is_ac:
        if has_off:
            return {
                "raw_text": raw_text,
                "command_text": text,
                "wake_detected": woke,
                "language": lang,
                "device": "ac",
                "action": "off",
                "params": {},
            }
        if num is not None and 16 <= num <= 30:
            return {
                "raw_text": raw_text,
                "command_text": text,
                "wake_detected": woke,
                "language": lang,
                "device": "ac",
                "action": "set_temp",
                "params": {"temperature": num},
            }
        if has_up or ("warm" in text.lower() or "garam" in text.lower() or "गर्म" in text):
            return {
                "raw_text": raw_text,
                "command_text": text,
                "wake_detected": woke,
                "language": lang,
                "device": "ac",
                "action": "temp_up",
                "params": {"delta": 1},
            }
        if has_down or ("cool" in text.lower() or "thanda" in text.lower() or "ठंडा" in text):
            return {
                "raw_text": raw_text,
                "command_text": text,
                "wake_detected": woke,
                "language": lang,
                "device": "ac",
                "action": "temp_down",
                "params": {"delta": -1},
            }
        if has_sleep:
            return {
                "raw_text": raw_text,
                "command_text": text,
                "wake_detected": woke,
                "language": lang,
                "device": "ac",
                "action": "set_mode",
                "params": {"mode": "sleep"},
            }
        if has_on:
            return {
                "raw_text": raw_text,
                "command_text": text,
                "wake_detected": woke,
                "language": lang,
                "device": "ac",
                "action": "on",
                "params": {},
            }
        if has_status:
            return {
                "raw_text": raw_text,
                "command_text": text,
                "wake_detected": woke,
                "language": lang,
                "device": "ac",
                "action": "status",
                "params": {},
            }

    # 4. TV Control
    if is_tv:
        lower_t = text.lower()
        app_labels = {
            "youtube": "YouTube",
            "netflix": "Netflix",
            "prime": "Prime Video",
            "hotstar": "Hotstar",
            "jiocinema": "JioCinema",
            "spotify": "Spotify",
        }
        for app_name, app_label in app_labels.items():
            if (
                app_name in lower_t
                or ("यूट्यूब" in text and app_name == "youtube")
                or ("जियोसिनेमा" in text and app_name == "jiocinema")
            ):
                return {
                    "raw_text": raw_text,
                    "command_text": text,
                    "wake_detected": woke,
                    "language": lang,
                    "device": "tv",
                    "action": "open_app",
                    "params": {"app": app_label},
                }
        if _contains_any(text, ("pause", "play", "ruko", "rok", "रोको", "पॉज", "प्ले")):
            return {
                "raw_text": raw_text,
                "command_text": text,
                "wake_detected": woke,
                "language": lang,
                "device": "tv",
                "action": "play_pause",
                "params": {},
            }
        if _contains_any(text, ("home", "main screen", "होम")):
            return {
                "raw_text": raw_text,
                "command_text": text,
                "wake_detected": woke,
                "language": lang,
                "device": "tv",
                "action": "home",
                "params": {},
            }
        if _contains_any(text, ("back", "piche", "वापस", "बैक", "पीछे")):
            return {
                "raw_text": raw_text,
                "command_text": text,
                "wake_detected": woke,
                "language": lang,
                "device": "tv",
                "action": "back",
                "params": {},
            }
        if has_unmute:
            return {
                "raw_text": raw_text,
                "command_text": text,
                "wake_detected": woke,
                "language": lang,
                "device": "tv",
                "action": "unmute",
                "params": {},
            }
        if has_mute or ("awaaz band" in lower_t or "awaz band" in lower_t or "आवाज बंद" in text):
            return {
                "raw_text": raw_text,
                "command_text": text,
                "wake_detected": woke,
                "language": lang,
                "device": "tv",
                "action": "mute",
                "params": {},
            }
        if _contains_any(text, ("volume", "awaaz", "awaz", "sound", "आवाज", "वॉल्यूम")):
            if has_up:
                return {
                    "raw_text": raw_text,
                    "command_text": text,
                    "wake_detected": woke,
                    "language": lang,
                    "device": "tv",
                    "action": "volume_up",
                    "params": {"delta": 5},
                }
            if has_down:
                return {
                    "raw_text": raw_text,
                    "command_text": text,
                    "wake_detected": woke,
                    "language": lang,
                    "device": "tv",
                    "action": "volume_down",
                    "params": {"delta": -5},
                }
            if num is not None:
                return {
                    "raw_text": raw_text,
                    "command_text": text,
                    "wake_detected": woke,
                    "language": lang,
                    "device": "tv",
                    "action": "set_volume",
                    "params": {"volume": max(0, min(100, num))},
                }
        if _contains_any(text, ("channel", "चैनल")):
            if num is not None:
                return {
                    "raw_text": raw_text,
                    "command_text": text,
                    "wake_detected": woke,
                    "language": lang,
                    "device": "tv",
                    "action": "set_channel",
                    "params": {"channel": max(1, num)},
                }
            if has_down or _contains_any(text, ("prev", "previous", "pichla", "पिछला")):
                return {
                    "raw_text": raw_text,
                    "command_text": text,
                    "wake_detected": woke,
                    "language": lang,
                    "device": "tv",
                    "action": "channel_down",
                    "params": {},
                }
            if has_up or _contains_any(text, ("next", "agla", "aage", "change", "badlo", "badal", "badal da", "dusra", "अगला", "बदलो", "बदल", "बदल द", "बदल दा", "बदला", "चेंज", "दूसरा")):
                return {
                    "raw_text": raw_text,
                    "command_text": text,
                    "wake_detected": woke,
                    "language": lang,
                    "device": "tv",
                    "action": "channel_up",
                    "params": {},
                }
        if has_off:
            return {
                "raw_text": raw_text,
                "command_text": text,
                "wake_detected": woke,
                "language": lang,
                "device": "tv",
                "action": "off",
                "params": {},
            }
        if has_on:
            return {
                "raw_text": raw_text,
                "command_text": text,
                "wake_detected": woke,
                "language": lang,
                "device": "tv",
                "action": "on",
                "params": {},
            }
        if has_status:
            return {
                "raw_text": raw_text,
                "command_text": text,
                "wake_detected": woke,
                "language": lang,
                "device": "tv",
                "action": "status",
                "params": {},
            }

    # 5. Atomberg Fan Control (also default target for speed/sleep/timer commands!)
    has_speed_word = _contains_any(text, ("speed", "gati", "रफ्तार", "स्पीड"))
    if is_fan or has_speed_word or has_sleep or has_timer or (num is not None and 1 <= num <= 6 and not is_ac and not is_tv):
        if has_timer:
            if has_off or num == 0:
                timer_code = 0
                hours_label = 0
            elif num in (1, 2, 3):
                timer_code = num
                hours_label = num
            elif num is not None and num >= 4:
                timer_code = 4  # Atomberg timer=4 represents 6 hours
                hours_label = 6
            else:
                timer_code = 1
                hours_label = 1
            return {
                "raw_text": raw_text,
                "command_text": text,
                "wake_detected": woke,
                "language": lang,
                "device": "fan",
                "action": "set_timer",
                "params": {"timer": timer_code, "hours": hours_label},
            }
        if has_sleep:
            return {
                "raw_text": raw_text,
                "command_text": text,
                "wake_detected": woke,
                "language": lang,
                "device": "fan",
                "action": "sleep_off" if has_off else "sleep_on",
                "params": {},
            }
        if has_off:
            return {
                "raw_text": raw_text,
                "command_text": text,
                "wake_detected": woke,
                "language": lang,
                "device": "fan",
                "action": "off",
                "params": {},
            }
        if num is not None and 1 <= num <= 6:
            return {
                "raw_text": raw_text,
                "command_text": text,
                "wake_detected": woke,
                "language": lang,
                "device": "fan",
                "action": "set_speed",
                "params": {"speed": num},
            }
        if _contains_any(text, ("full", "max", "maximum", "फुल", "मैक्स")):
            return {
                "raw_text": raw_text,
                "command_text": text,
                "wake_detected": woke,
                "language": lang,
                "device": "fan",
                "action": "set_speed",
                "params": {"speed": 6},
            }
        if has_up:
            return {
                "raw_text": raw_text,
                "command_text": text,
                "wake_detected": woke,
                "language": lang,
                "device": "fan",
                "action": "speed_up",
                "params": {"delta": 1},
            }
        if has_down:
            return {
                "raw_text": raw_text,
                "command_text": text,
                "wake_detected": woke,
                "language": lang,
                "device": "fan",
                "action": "speed_down",
                "params": {"delta": -1},
            }
        if has_on:
            return {
                "raw_text": raw_text,
                "command_text": text,
                "wake_detected": woke,
                "language": lang,
                "device": "fan",
                "action": "on",
                "params": {},
            }
        if has_status:
            return {
                "raw_text": raw_text,
                "command_text": text,
                "wake_detected": woke,
                "language": lang,
                "device": "fan",
                "action": "status",
                "params": {},
            }

    # 6. Context & Bare-Action Fallbacks (so Billa understands natural short commands!)
    if num is not None and 16 <= num <= 30 and not is_tv and not is_fan:
        return {
            "raw_text": raw_text,
            "command_text": text,
            "wake_detected": woke,
            "language": lang,
            "device": "ac",
            "action": "set_temp",
            "params": {"temperature": num},
        }

    if has_up or has_down or has_on or has_off:
        ctx_dev = last_device if last_device in ("fan", "ac", "tv") else "fan"
        if has_off:
            ctx_act, ctx_params = "off", {}
        elif has_on:
            ctx_act, ctx_params = "on", {}
        elif has_up:
            if ctx_dev == "tv":
                ctx_act, ctx_params = "volume_up", {"delta": 5}
            elif ctx_dev == "ac":
                ctx_act, ctx_params = "temp_up", {"delta": 1}
            else:
                ctx_act, ctx_params = "speed_up", {"delta": 1}
        else:
            if ctx_dev == "tv":
                ctx_act, ctx_params = "volume_down", {"delta": -5}
            elif ctx_dev == "ac":
                ctx_act, ctx_params = "temp_down", {"delta": -1}
            else:
                ctx_act, ctx_params = "speed_down", {"delta": -1}
        return {
            "raw_text": raw_text,
            "command_text": text,
            "wake_detected": woke,
            "language": lang,
            "device": ctx_dev,
            "action": ctx_act,
            "params": ctx_params,
        }

    # 7. General Assistant Intents
    if has_status:
        return {
            "raw_text": raw_text,
            "command_text": text,
            "wake_detected": woke,
            "language": lang,
            "device": "all",
            "action": "status",
            "params": {},
        }
    if has_time:
        return {
            "raw_text": raw_text,
            "command_text": text,
            "wake_detected": woke,
            "language": lang,
            "device": "assistant",
            "action": "time",
            "params": {},
        }
    if has_greet:
        return {
            "raw_text": raw_text,
            "command_text": text,
            "wake_detected": woke,
            "language": lang,
            "device": "assistant",
            "action": "greet",
            "params": {},
        }

    return {
        "raw_text": raw_text,
        "command_text": text,
        "wake_detected": woke,
        "language": lang,
        "device": "assistant",
        "action": "unknown",
        "params": {},
    }


def parse_best_intent(
    candidates: List[str],
    forced_lang: str = "auto",
    last_device: str = "",
) -> Dict[str, Any]:
    """Evaluate STT alternatives and return the best actionable intent."""
    cleaned = [c.strip() for c in (candidates or []) if c and c.strip()]
    if not cleaned:
        return parse_intent("", forced_lang=forced_lang, last_device=last_device)

    best = parse_intent(cleaned[0], forced_lang=forced_lang, last_device=last_device)
    if best.get("action") not in ("unknown", "wake"):
        return best

    for alt in cleaned[1:]:
        candidate = parse_intent(alt, forced_lang=forced_lang, last_device=last_device)
        if candidate.get("action") not in ("unknown", "wake"):
            if forced_lang == "auto" and best.get("language") == "bhojpuri":
                candidate["language"] = "bhojpuri"
            return candidate
        if best.get("action") == "unknown" and candidate.get("action") == "wake":
            best = candidate

    return best


def build_reply(intent: Dict[str, Any], states: Dict[str, Any], extra: Optional[Dict[str, Any]] = None) -> Tuple[str, str]:
    """Generate natural reply text and speech locale ('hi-IN' or 'en-IN')."""
    lang = intent.get("language", "hindi")
    dev = intent.get("device")
    act = intent.get("action")
    params = intent.get("params", {})
    extra = extra or {}

    tts_lang = "en-IN" if lang == "english" else "hi-IN"

    fan = states.get("fan", {})
    ac = states.get("ac", {})
    tv = states.get("tv", {})

    if extra.get("offline_error"):
        if lang == "bhojpuri":
            return "मालिक, Atomberg पंखा अभी Wi-Fi से ऑफलाइन बा (503). एक बेर Wi-Fi चेक कर लीं।", tts_lang
        if lang == "hindi":
            return "Atomberg पंखा अभी Wi-Fi से ऑफलाइन है (503). कृपया पंखे का Wi-Fi कनेक्शन चेक करें।", tts_lang
        return "Your Atomberg fan appears offline on Wi-Fi right now (503). Please check its Wi-Fi connection.", tts_lang

    if extra.get("tv_error"):
        err = extra["tv_error"]
        if lang == "bhojpuri":
            return f"मालिक, Android TV से कनेक्ट ना हो पाइल: {err}", tts_lang
        if lang == "hindi":
            return f"Android TV से कनेक्ट नहीं हो पाया: {err}", tts_lang
        return f"Could not reach Android TV: {err}", tts_lang

    if extra.get("ac_error"):
        err = extra["ac_error"]
        if lang == "bhojpuri":
            return f"मालिक, AC ब्रिज में दिक्कत आइल: {err}", tts_lang
        if lang == "hindi":
            return f"AC कंट्रोल में दिक्कत आई: {err}", tts_lang
        return f"AC bridge error: {err}", tts_lang

    if dev == "assistant":
        if act == "wake":
            if lang == "bhojpuri":
                return "हाँ मालिक? बोलिए!", tts_lang
            if lang == "hindi":
                return "जी बोलिए?", tts_lang
            return "Yes?", tts_lang
        if act == "greet":
            if lang == "bhojpuri":
                return "प्रणाम मालिक! सब बढ़िया बा। पंखा, AC या TV — बोलिए का चलाईं?", tts_lang
            if lang == "hindi":
                return "नमस्ते! मैं बिल्ला हूँ, एकदम बढ़िया। बताइए पंखा, एसी या टीवी में क्या कंट्रोल करूँ?", tts_lang
            return "Hello! I am Billa, ready to control your Atomberg fan, AC, and TV.", tts_lang
        if act == "time":
            now_str = datetime.now().strftime("%I:%M %p")
            if lang == "bhojpuri":
                return f"अभी {now_str} बजत बा मालिक।", tts_lang
            if lang == "hindi":
                return f"अभी {now_str} बज रहे हैं।", tts_lang
            return f"The current time is {now_str}.", tts_lang
        if lang == "bhojpuri":
            return "फेर से बोलीं मालिक? जैसे: पंखा चालू कर दा।", tts_lang
        if lang == "hindi":
            return "दोबारा बोलिए? जैसे: पंखा चालू करो।", tts_lang
        return "Please say that again, like 'turn on fan'.", tts_lang

    if dev == "all":
        if act == "off":
            if lang == "bhojpuri":
                return "ठीक बा मालिक! पंखा, AC आ TV सब बंद कर देहनी।", tts_lang
            if lang == "hindi":
                return "ठीक है, पंखा, एसी और टीवी सब बंद कर दिए गए हैं।", tts_lang
            return "Done! Turned off the fan, AC, and TV.", tts_lang
        if act == "on":
            if lang == "bhojpuri":
                return "लीं मालिक! पंखा, AC आ TV सब चालू कर देहनी।", tts_lang
            if lang == "hindi":
                return "जी, पंखा, एसी और टीवी सभी चालू कर दिए गए हैं।", tts_lang
            return "All devices have been turned on.", tts_lang
        f_txt = f"ON (speed {fan.get('speed')})" if fan.get("power") else "OFF"
        a_txt = f"ON ({ac.get('temperature')}°C)" if ac.get("power") else "OFF"
        t_txt = f"ON (vol {tv.get('volume')})" if tv.get("power") else "OFF"
        if lang == "bhojpuri":
            return f"अभी के हाल ई बा: पंखा {f_txt}, AC {a_txt}, आ TV {t_txt} बा।", tts_lang
        if lang == "hindi":
            return f"अभी का स्टेटस: पंखा {f_txt}, एसी {a_txt}, और टीवी {t_txt} है।", tts_lang
        return f"Current status: Fan is {f_txt}, AC is {a_txt}, and TV is {t_txt}.", tts_lang

    if dev == "fan":
        spd = fan.get("speed", 3)
        if act == "on":
            if lang == "bhojpuri":
                return f"हाँ मालिक! Atomberg पंखा चालू कर देहनी, स्पीड {spd} पे बा।", tts_lang
            if lang == "hindi":
                return f"जी, Atomberg पंखा चालू कर दिया है, स्पीड {spd} पर है।", tts_lang
            return f"Atomberg fan is now ON at speed {spd}.", tts_lang
        if act == "off":
            if lang == "bhojpuri":
                return "ठीक बा मालिक, पंखा बंद कर देहनी।", tts_lang
            if lang == "hindi":
                return "ठीक है, पंखा बंद कर दिया है।", tts_lang
            return "Atomberg fan has been turned OFF.", tts_lang
        if act in ("set_speed", "speed_up", "speed_down"):
            if lang == "bhojpuri":
                return f"लीं मालिक! पंखा के स्पीड {spd} पे सेट कर देहनी।", tts_lang
            if lang == "hindi":
                return f"पंखे की स्पीड {spd} कर दी गई है।", tts_lang
            return f"Fan speed set to {spd}.", tts_lang
        if act == "sleep_on":
            if lang == "bhojpuri":
                return "पंखा में स्लीप मोड लगा देहनी मालिक, आराम से सूतीं।", tts_lang
            if lang == "hindi":
                return "पंखे में स्लीप मोड ऑन कर दिया है।", tts_lang
            return "Fan sleep mode is now enabled.", tts_lang
        if act == "sleep_off":
            if lang == "bhojpuri":
                return "स्लीप मोड हटा देहनी मालिक।", tts_lang
            if lang == "hindi":
                return "पंखे का स्लीप मोड बंद कर दिया है।", tts_lang
            return "Fan sleep mode disabled.", tts_lang
        if act == "set_timer":
            hrs = params.get("hours", 0)
            if hrs == 0:
                if lang == "bhojpuri":
                    return "पंखा के टाइमर बंद कर देहनी मालिक।", tts_lang
                if lang == "hindi":
                    return "पंखे का टाइमर बंद कर दिया है।", tts_lang
                return "Fan timer turned off.", tts_lang
            if lang == "bhojpuri":
                return f"पंखा में {hrs} घंटा के टाइमर लगा देहनी मालिक।", tts_lang
            if lang == "hindi":
                return f"पंखे पर {hrs} घंटे का टाइमर सेट कर दिया है।", tts_lang
            return f"Fan timer set for {hrs} hour(s).", tts_lang
        if act == "led_on":
            if lang == "bhojpuri":
                return "पंखा के लाइट बार देहनी मालिक।", tts_lang
            if lang == "hindi":
                return "पंखे की लाइट चालू कर दी है।", tts_lang
            return "Fan LED light turned ON.", tts_lang
        if act == "led_off":
            if lang == "bhojpuri":
                return "पंखा के लाइट बुझा देहनी मालिक।", tts_lang
            if lang == "hindi":
                return "पंखे की लाइट बंद कर दी है।", tts_lang
            return "Fan LED light turned OFF.", tts_lang
        if act == "led_brightness":
            br = fan.get("brightness", 80)
            if lang == "bhojpuri":
                return f"पंखा के लाइट ब्राइटनेस {br} परसेंट कर देहनी।", tts_lang
            if lang == "hindi":
                return f"पंखे की लाइट ब्राइटनेस {br} प्रतिशत कर दी है।", tts_lang
            return f"Fan light brightness set to {br}%.", tts_lang
        if act == "status":
            if lang == "bhojpuri":
                return f"पंखा अभी {'चालू बा' if fan.get('power') else 'बंद बा'}, स्पीड {spd} पे।", tts_lang
            if lang == "hindi":
                return f"पंखा अभी {'चालू है' if fan.get('power') else 'बंद है'}, स्पीड {spd} है।", tts_lang
            return f"Atomberg fan is {'ON' if fan.get('power') else 'OFF'} at speed {spd}.", tts_lang

    if dev == "ac":
        temp = ac.get("temperature", 24)
        if act == "on":
            if lang == "bhojpuri":
                return f"AC चालू कर देहनी मालिक, {temp} डिग्री पे बा।", tts_lang
            if lang == "hindi":
                return f"एसी चालू कर दिया है, तापमान {temp} डिग्री पर है।", tts_lang
            return f"AC is now ON at {temp}°C.", tts_lang
        if act == "off":
            if lang == "bhojpuri":
                return "AC बंद कर देहनी मालिक।", tts_lang
            if lang == "hindi":
                return "एसी बंद कर दिया है।", tts_lang
            return "AC has been turned OFF.", tts_lang
        if act in ("set_temp", "temp_up", "temp_down"):
            if lang == "bhojpuri":
                return f"लीं मालिक, AC {temp} डिग्री पे सेट कर देहनी।", tts_lang
            if lang == "hindi":
                return f"एसी का तापमान {temp} डिग्री सेट कर दिया है।", tts_lang
            return f"AC temperature set to {temp}°C.", tts_lang
        if act == "set_mode":
            mode = ac.get("mode", "cool")
            if lang == "bhojpuri":
                return f"AC के मोड {mode} पे कर देहनी मालिक।", tts_lang
            if lang == "hindi":
                return f"एसी को {mode} मोड पर कर दिया है।", tts_lang
            return f"AC set to {mode} mode.", tts_lang
        if act == "status":
            if lang == "bhojpuri":
                return f"AC अभी {'चालू बा' if ac.get('power') else 'बंद बा'}, {temp} डिग्री पे।", tts_lang
            if lang == "hindi":
                return f"एसी अभी {'चालू है' if ac.get('power') else 'बंद है'}, {temp} डिग्री पर।", tts_lang
            return f"AC is {'ON' if ac.get('power') else 'OFF'} at {temp}°C.", tts_lang

    if dev == "tv":
        vol = tv.get("volume", 25)
        ch = tv.get("channel", 101)
        if act == "on":
            if lang == "bhojpuri":
                return "TV चालू कर देहनी मालिक।", tts_lang
            if lang == "hindi":
                return "टीवी चालू कर दिया है।", tts_lang
            return "TV is now ON.", tts_lang
        if act == "off":
            if lang == "bhojpuri":
                return "TV बंद कर देहनी मालिक।", tts_lang
            if lang == "hindi":
                return "टीवी बंद कर दिया है।", tts_lang
            return "TV has been turned OFF.", tts_lang
        if act == "mute":
            if lang == "bhojpuri":
                return "TV के आवाज म्यूट कर देहनी मालिक।", tts_lang
            if lang == "hindi":
                return "टीवी म्यूट कर दिया है।", tts_lang
            return "TV is muted.", tts_lang
        if act == "unmute":
            if lang == "bhojpuri":
                return "TV के आवाज वापस चालू कर देहनी मालिक।", tts_lang
            if lang == "hindi":
                return "टीवी अनम्यूट कर दिया है।", tts_lang
            return "TV is unmuted.", tts_lang
        if act in ("volume_up", "volume_down", "set_volume"):
            if lang == "bhojpuri":
                return f"TV के आवाज {vol} पे कर देहनी मालिक।", tts_lang
            if lang == "hindi":
                return f"टीवी का वॉल्यूम {vol} कर दिया है।", tts_lang
            return f"TV volume set to {vol}.", tts_lang
        if act in ("channel_up", "channel_down", "set_channel"):
            if lang == "bhojpuri":
                return f"TV चैनल {ch} लगा देहनी मालिक।", tts_lang
            if lang == "hindi":
                return f"टीवी चैनल {ch} लगा दिया है।", tts_lang
            return f"Switched TV to channel {ch}.", tts_lang
        if act == "open_app":
            app = tv.get("app", "YouTube")
            if lang == "bhojpuri":
                return f"TV पर {app} खोल देहनी मालिक।", tts_lang
            if lang == "hindi":
                return f"टीवी पर {app} खोल दिया है।", tts_lang
            return f"Opened {app} on TV.", tts_lang
        if act in ("play_pause", "home", "back", "ok", "dpad_up", "dpad_down", "dpad_left", "dpad_right"):
            if lang == "bhojpuri":
                return f"TV पर {act.replace('_', ' ')} कमांड भेज देहनी मालिक।", tts_lang
            if lang == "hindi":
                return f"टीवी पर {act.replace('_', ' ')} कर दिया है।", tts_lang
            return f"Sent {act.replace('_', ' ')} to Android TV.", tts_lang
        if act == "status":
            if lang == "bhojpuri":
                return f"TV अभी {'चालू बा' if tv.get('power') else 'बंद बा'}, चैनल {ch}, आवाज {vol} बा।", tts_lang
            if lang == "hindi":
                return f"टीवी अभी {'चालू है' if tv.get('power') else 'बंद है'}, चैनल {ch}, वॉल्यूम {vol}.", tts_lang
            return f"TV is {'ON' if tv.get('power') else 'OFF'} on channel {ch}, volume {vol}.", tts_lang

    return "Command processed.", tts_lang
