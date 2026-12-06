import html
import logging
import re
import threading
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

import emoji

from app.core.config import settings

logger = logging.getLogger(__name__)


class LanguageDetector:
    """Hybrid offline language detection using script analysis, lexical rules, and py3langid.

    Detection is intentionally decoupled from ``MODERATION_SUPPORTED_LANGUAGES`` (``en`` by
    default). Only verified English inputs receive ``is_supported=True``; Hindi, Marathi,
    Nepali, Sanskrit, Hinglish, Romanized Indic, mixed-language, other non-English, and
    uncertain/ambiguous inputs all return ``is_supported=False`` so callers skip the
    English toxicity model and route submissions to human review without fabricated
    confidence scores.
    """

    URL_PATTERN = re.compile(r"https?://\S+|www\.\S+|\[URL\]", re.IGNORECASE)
    MENTION_PATTERN = re.compile(r"@\w+|@USER\b")
    HTML_APOS_PATTERN = re.compile(r"&(?:amp;)?(?:#?x0*27|#0*39|apos);", re.IGNORECASE)

    # Unicode script matchers
    DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
    DEVANAGARI_WORD_RE = re.compile(r"[\u0900-\u097F]+")
    MARATHI_STRICT_CHARS = re.compile(r"[\u0933]")  # ळ
    MARATHI_CHANDRA_CHARS = re.compile(r"[\u0972-\u0975]")  # ॲ, ॳ, ॴ, ॵ
    SANSKRIT_VISARGA_RE = re.compile(r"[\u0900-\u097F]+\u0903")

    ARABIC_PERSIAN_RE = re.compile(r"[\u0600-\u06FF]")
    URDU_MARKERS_RE = re.compile(r"[\u0679\u067E\u0686\u0688\u0691\u0698\u06AF\u06BA\u06BE\u06C1\u06D2]")
    CJK_RE = re.compile(r"[\u4E00-\u9FFF\u3040-\u30FF\uAC00-\uD7AF]")

    OTHER_SCRIPT_RANGES: Tuple[Tuple[str, str, str, int, int], ...] = (
        ("bn", "Bengali", "bengali", 0x0980, 0x09FF),
        ("pa", "Punjabi (Gurmukhi)", "gurmukhi", 0x0A00, 0x0A7F),
        ("gu", "Gujarati", "gujarati", 0x0A80, 0x0AFF),
        ("or", "Odia", "odia", 0x0B00, 0x0B7F),
        ("ta", "Tamil", "tamil", 0x0B80, 0x0BFF),
        ("te", "Telugu", "telugu", 0x0C00, 0x0C7F),
        ("kn", "Kannada", "kannada", 0x0C80, 0x0CFF),
        ("ml", "Malayalam", "malayalam", 0x0D00, 0x0D7F),
        ("ru", "Cyrillic / Slavic", "cyrillic", 0x0400, 0x04FF),
        ("el", "Greek", "greek", 0x0370, 0x03FF),
    )

    LANGUAGE_NAMES: Dict[str, str] = {
        "en": "English",
        "hi": "Hindi",
        "mr": "Marathi",
        "ne": "Nepali",
        "sa": "Sanskrit",
        "gom": "Konkani",
        "ur": "Urdu",
        "ar": "Arabic",
        "fa": "Persian",
        "zh": "Chinese",
        "ja": "Japanese",
        "ko": "Korean",
        "es": "Spanish",
        "fr": "French",
        "de": "German",
        "pt": "Portuguese",
        "it": "Italian",
        "nl": "Dutch",
        "id": "Indonesian",
        "ms": "Malay",
        "tr": "Turkish",
        "pl": "Polish",
        "sv": "Swedish",
        "ru": "Russian",
        "uk": "Ukrainian",
        "vi": "Vietnamese",
        "th": "Thai",
        "bn": "Bengali",
        "pa": "Punjabi",
        "gu": "Gujarati",
        "ta": "Tamil",
        "te": "Telugu",
        "kn": "Kannada",
        "ml": "Malayalam",
    }

    # Devanagari high-signal function words / closed-class morphology
    HI_DEVANAGARI_WORDS = frozenset({
        "है", "हैं", "हूँ", "हूं", "था", "थी", "थे", "नहीं", "नही", "मैं", "तुम", "तुम्हें",
        "तुम्हारा", "तुम्हारी", "तुम्हारे", "आप", "आपका", "आपकी", "हम", "हमारा", "हमारी",
        "वह", "यह", "वे", "ये", "मेरा", "मेरी", "मेरे", "मुझे", "उसे", "इसे", "हमें",
        "और", "लेकिन", "मगर", "क्योंकि", "इसलिए", "किंतु", "परंतु", "क्या", "कैसे",
        "कैसा", "कैसी", "क्यों", "कौन", "कहाँ", "कहां", "कब", "रहा", "रही", "रहे",
        "होगा", "होगी", "होंगे", "करना", "करने", "करता", "करती", "करते", "चाहिए",
        "सकता", "सकती", "सकते", "बहुत", "अच्छा", "अच्छी", "अच्छे", "बुरा", "बुरी",
        "किताब", "बात", "वाला", "वाली", "वाले", "में", "को", "से", "पर", "का", "की",
        "के", "लिए", "साथ", "भी", "कोई", "कुछ", "अभी", "यहाँ", "वहाँ",
    })
    MR_DEVANAGARI_WORDS = frozenset({
        "आहे", "आहेत", "नाही", "नाहीत", "होता", "होती", "होते", "होतो", "होतेस",
        "मी", "तुम्ही", "आम्ही", "आपण", "माझा", "माझी", "माझे", "माझं", "तुझा", "तुझी",
        "तुझे", "तुझं", "त्याचा", "त्याची", "त्याचे", "तिचा", "तिची", "मला", "तुला",
        "त्याला", "तिला", "आम्हाला", "तुम्हाला", "आणि", "पण", "परंतु", "काय", "कसा",
        "कसी", "कसे", "कसं", "कोण", "कुठे", "केव्हा", "का", "करत", "करतो", "करते",
        "करतात", "झाला", "झाली", "झाले", "झालं", "बरोबर", "खूप", "सुंदर", "मजकूर",
        "कार्यक्रम", "हा", "ही", "हे", "ती", "ते", "त्यांनी", "यांनी", "आमचे", "तुमचे",
        "पाहिजे", "नको", "आहात", "आहोत", "आज", "उद्या", "काल", "घरी", "जात", "बाळ",
    })
    MR_SUFFIX_RE = re.compile(
        r"[\u0900-\u097F]{2,}(?:मध्ये|पासून|साठी|मुळे|कडे|पर्यंत|ला|ना|च्या|ची|चे|चा|तून|वर|शी)$"
    )
    NE_DEVANAGARI_WORDS = frozenset({
        "छ", "छु", "छन्", "छौ", "गर्छु", "गर्छ", "गर्ने", "गर्दै", "माया", "तपाईं",
        "हामी", "मेरो", "तिम्रो", "यो", "त्यो", "म", "थियो", "थिए", "भने", "होइन",
        "राम्रो", "नेपाल", "देशलाई", "मानिस", "हुन्",
    })
    SA_DEVANAGARI_WORDS = frozenset({
        "अस्ति", "सन्ति", "भवति", "मम", "तव", "अहम्", "वयम्", "त्वम्", "एव",
        "इति", "सह", "च", "तथा", "नमः", "गच्छति", "पठति", "अत्र", "तत्र",
    })

    # Urdu vs Arabic lexical cues
    URDU_WORDS = frozenset({
        "یہ", "ہے", "ہیں", "نہیں", "اور", "ایک", "کا", "کی", "کے", "کو",
        "میں", "سے", "پر", "اچھا", "بہت", "کیا", "آپ", "تم", "ہم", "دن",
    })

    # Non-English Latin function words (fallback and verification aids)
    SPANISH_WORDS = frozenset({
        "el", "la", "los", "las", "de", "en", "y", "que", "con", "por", "para",
        "un", "una", "es", "son", "hola", "amigos", "como", "estan", "hoy",
        "bueno", "todos", "muy", "gracias", "pero", "porque", "cuando",
    })
    FRENCH_WORDS = frozenset({
        "le", "la", "les", "un", "une", "des", "est", "sont", "avec", "pour",
        "dans", "sur", "tout", "monde", "bonjour", "merci", "comment", "vous",
        "nous", "cest", "pas", "tres", "bien", "mais",
    })
    GERMAN_WORDS = frozenset({
        "der", "die", "das", "ein", "eine", "und", "ist", "sind", "nicht",
        "ich", "du", "wir", "sie", "sehr", "gut", "heute", "morgen", "warum",
        "aber", "oder", "mit", "fuer", "auch", "wichtig", "bin",
    })

    # Unambiguous Romanized Hindi/Urdu tokens (must not overlap with English words)
    STRONG_ROMAN_HINDI_WORDS = frozenset({
        "nahi", "nahin", "nhi", "hai", "hain", "hoon", "kya", "kyu", "kyun",
        "kyunki", "kaise", "kaisa", "kaisi", "kaun", "kab", "kahan", "kidhar",
        "tum", "tumhe", "tumhen", "tumse", "tumhara", "tumhari", "tumhare",
        "tujhe", "tujhse", "tujhko", "mujhe", "mujhse", "mujhko",
        "mera", "meri", "mere", "aap", "aapka", "aapki", "aapke", "aapko",
        "humara", "humari", "humare", "humein", "hamara", "hamari", "hamare",
        "unhe", "unhen", "unka", "unki", "unke", "uska", "uski", "uske",
        "iska", "iski", "iske", "yeh", "woh", "apna", "apni", "apne",
        "bahut", "bohot", "boht", "bht", "karni", "karna", "karne", "karo",
        "karta", "karti", "karte", "karunga", "karungi", "kiya", "raha", "rahi",
        "rahe", "hoga", "hogi", "honge", "hua", "hui", "huye", "hona",
        "chahiye", "sakta", "sakti", "sakte", "baat", "baatein", "bhai",
        "bhaiya", "yaar", "dost", "achha", "accha", "achhi", "acchi",
        "achhe", "acche", "theek", "thik", "bura", "buri", "bure", "pagal",
        "bakwas", "bewakoof", "ghatiya", "kamina", "kamine", "saala", "saale",
        "abey", "samajh", "samjho", "lagta", "lagti", "lagte", "bolna",
        "bolo", "bola", "boli", "dekho", "dekha", "dekh", "suno", "chalo",
        "chal", "jao", "aao", "aaya", "aayi", "aaye", "milte", "kuch", "kuchh",
        "abhi", "yahan", "wahan", "saath", "sath", "pyaar", "pyar", "bhi",
        "sirf", "bilkul", "matlab", "zyada", "jyada", "kaafi", "zindagi",
        "waqt", "subah", "raat", "ghar", "kaam", "paisa", "paise", "ladka",
        "ladki", "logon", "wala", "wali", "wale", "aaj", "maza", "aur",
        "lekin", "agar", "magar", "phir", "chup", "gussa", "khush", "udaas",
        "tha", "thi", "kitab", "mandir", "duniya", "behen", "didi", "khana",
    })

    # Unambiguous Romanized Marathi tokens
    STRONG_ROMAN_MARATHI_WORDS = frozenset({
        "aahe", "aahet", "ahe", "ahet", "tumhi", "amhi", "aamhi", "aapan",
        "majha", "maza", "majhi", "mazi", "majhe", "maze", "tujha", "tuza",
        "tujhi", "tuzi", "mala", "tula", "tyala", "tila", "amhala", "tumhala",
        "aani", "kasa", "kashi", "kase", "kuthe", "kothe", "kevha", "karat",
        "karto", "jhala", "zhala", "jhali", "zhali", "jhale", "zhale", "khup",
        "khoop", "barobar", "bhau", "nako", "pahije", "udya", "aahat", "aahot",
        "anand", "chhan", "chan", "mhane", "mhanun", "ghari", "sagle", "sagla",
    })

    STRONG_ROMAN_INDIC_WORDS = STRONG_ROMAN_HINDI_WORDS | STRONG_ROMAN_MARATHI_WORDS

    # Ambiguous / short words that overlap with English or other Latin languages.
    # NEVER allowed to trigger Hinglish or Romanized Indic on their own.
    AMBIGUOUS_INDIC_WORDS = frozenset({
        "main", "ho", "h", "hu", "kar", "me", "mein", "hum", "he", "se", "ko",
        "ka", "ki", "ke", "ne", "ye", "wo", "na", "to", "pe", "par", "tak",
        "din", "kal", "sab", "koi", "mat", "ban", "man", "bol", "kam", "hi",
        "kay", "mi", "te", "tya", "pan", "ha", "ek", "do", "ani", "ba", "re",
        "tu", "no", "si", "jo", "ja",
    })

    # Offline English stopwords and common vocabulary for positive verification
    # and distinguishing genuine code-mixed Hinglish from pure Romanized Indic.
    ENGLISH_FUNCTION_WORDS = frozenset({
        "i", "me", "my", "mine", "myself", "you", "your", "yours", "yourself",
        "he", "him", "his", "she", "her", "hers", "it", "its", "itself",
        "we", "us", "our", "ours", "they", "them", "their", "theirs",
        "this", "that", "these", "those", "who", "whom", "whose", "which", "what",
        "a", "an", "the", "and", "or", "but", "if", "because", "while", "although",
        "when", "where", "why", "how", "is", "am", "are", "was", "were", "be",
        "been", "being", "have", "has", "had", "do", "does", "did", "will",
        "would", "shall", "should", "can", "could", "may", "might", "must",
        "in", "on", "at", "by", "for", "with", "about", "against", "between",
        "into", "through", "during", "before", "after", "above", "below", "to",
        "from", "up", "down", "out", "off", "over", "under", "again", "then",
        "here", "there", "all", "any", "both", "each", "few", "more", "most",
        "other", "some", "such", "no", "nor", "not", "only", "own", "same",
        "so", "than", "too", "very", "just", "now", "don't", "doesn't",
        "didn't", "won't", "can't", "couldn't", "shouldn't", "isn't", "aren't",
        "i'm", "you're", "we're", "they're", "it's", "that's",
    })

    ENGLISH_COMMON_WORDS = frozenset({
        "hello", "hi", "hey", "thanks", "thank", "please", "sorry", "yes", "okay",
        "good", "great", "nice", "best", "better", "wonderful", "awesome",
        "amazing", "bad", "worst", "terrible", "horrible", "stupid", "idiot",
        "idiots", "moron", "dumb", "jerk", "trash", "garbage", "shut", "quietly",
        "leave", "door", "hate", "love", "kill", "death", "die", "punch", "face",
        "hurt", "attack", "fight", "protect", "respect", "equal", "belong",
        "dangerous", "inferior", "excluded", "banned", "kicked", "parasites",
        "crime", "crimes", "discrimination", "minorities", "minority", "religion",
        "religious", "mosque", "church", "temple", "muslim", "muslims",
        "christian", "christians", "jewish", "jews", "hindu", "hindus", "sikh",
        "islam", "christianity", "judaism", "buddhism", "immigrants", "country",
        "society", "town", "neighborhood", "people", "person", "friend", "friends",
        "family", "community", "volunteers", "organized", "food", "drive",
        "class", "history", "learning", "artificial", "intelligence",
        "transformers", "language", "day", "today", "tomorrow", "morning",
        "night", "time", "week", "year", "work", "issue", "problem", "main",
        "still", "unresolved", "saw", "scale", "train", "race", "meet", "block",
        "car", "book", "read", "story", "post", "posts", "comment", "reply",
        "caption", "video", "photo", "image", "media", "article", "event",
        "title", "description", "location", "meetup", "thoughtful", "discussion",
        "first", "second", "paragraph", "ordinary", "text", "updated", "original",
        "private", "public", "content", "happy", "sad", "angry", "fake", "real",
        "true", "false", "right", "wrong", "stop", "lying", "talking", "keep",
        "visited", "having", "going", "making", "doing", "saying", "getting",
        "everyone", "anyone", "someone", "nothing", "something", "everything",
        "always", "never", "really", "actually", "maybe", "probably", "home",
        "school", "college", "office", "world", "life", "way", "thing", "things",
        "place", "house", "room", "water", "money", "need", "want", "like",
        "know", "think", "feel", "make", "take", "give", "come", "go", "see",
        "look", "say", "tell", "ask", "try", "use", "find", "put", "call",
        "show", "help", "play", "run", "move", "live", "believe", "hold",
        "bring", "happen", "write", "provide", "sit", "stand", "lose", "pay",
        "include", "continue", "set", "learn", "change", "lead", "understand",
        "watch", "follow", "create", "speak", "allow", "add", "spend", "grow",
        "open", "walk", "win", "offer", "remember", "consider", "appear", "buy",
        "wait", "serve", "send", "expect", "build", "stay", "fall", "cut",
        "reach", "remain", "suggest", "raise", "pass", "sell", "require",
        "report", "decide", "pull", "mixed",
    })

    ENGLISH_MORPH_RE = re.compile(
        r"^[a-z]{5,}(?:tion|sion|ment|ness|able|ible|ous|ful|less|ity|ize|ise|ally|ing|ed|ly)$"
    )

    _lock = threading.Lock()
    _full_identifier: Any = None
    _devanagari_identifier: Any = None
    _stat_init_attempted: bool = False
    _stat_unavailable: bool = False

    @classmethod
    def _ensure_identifiers(cls) -> bool:
        """Lazily load offline py3langid models without raising on failure."""
        if cls._stat_init_attempted:
            return not cls._stat_unavailable
        with cls._lock:
            if cls._stat_init_attempted:
                return not cls._stat_unavailable
            cls._stat_init_attempted = True
            try:
                from py3langid.langid import _load_identifier

                full_ident = _load_identifier(norm_probs=True)
                dev_langs = [c for c in ("hi", "mr", "ne", "sa") if c in full_ident.nb_classes]
                dev_ident = _load_identifier(norm_probs=True, langs=dev_langs) if dev_langs else None
                cls._full_identifier = full_ident
                cls._devanagari_identifier = dev_ident
                cls._stat_unavailable = False
                return True
            except Exception as exc:
                logger.warning(
                    "py3langid statistical detector unavailable (%s); using conservative rule-based fallback.",
                    type(exc).__name__,
                )
                cls._full_identifier = None
                cls._devanagari_identifier = None
                cls._stat_unavailable = True
                return False

    @classmethod
    def _rank_full(cls, text: str) -> Optional[List[Tuple[str, float]]]:
        if not cls._ensure_identifiers() or cls._full_identifier is None:
            return None
        try:
            return cls._full_identifier.rank(text)
        except Exception as exc:
            logger.warning("py3langid ranking failed (%s); falling back.", type(exc).__name__)
            return None

    @classmethod
    def _rank_devanagari(cls, text: str) -> Optional[List[Tuple[str, float]]]:
        if not cls._ensure_identifiers() or cls._devanagari_identifier is None:
            return None
        try:
            return cls._devanagari_identifier.rank(text)
        except Exception as exc:
            logger.warning("py3langid Devanagari ranking failed (%s); falling back.", type(exc).__name__)
            return None

    @staticmethod
    def _supported_languages() -> set[str]:
        return {
            item.strip().lower()
            for item in settings.MODERATION_SUPPORTED_LANGUAGES.split(",")
            if item.strip()
        }

    @classmethod
    def _prepare_for_detection(cls, text: str) -> str:
        """Normalize text and strip URLs, mentions, placeholders, and emojis before detection."""
        if not text or not text.strip():
            return ""
        cleaned = cls.HTML_APOS_PATTERN.sub("'", text)
        cleaned = html.unescape(html.unescape(cleaned))
        cleaned = unicodedata.normalize("NFKC", cleaned)
        cleaned = cls.URL_PATTERN.sub(" ", cleaned)
        cleaned = cls.MENTION_PATTERN.sub(" ", cleaned)
        cleaned = re.sub(r"#(\w+)", r"\1", cleaned)
        cleaned = emoji.replace_emoji(cleaned, replace=" ")
        cleaned = re.sub(r"([a-zA-Z])\1{2,}", r"\1\1", cleaned)
        return re.sub(r"\s+", " ", cleaned).strip()

    @classmethod
    def _script_counts(cls, text: str) -> Dict[str, int]:
        counts: Dict[str, int] = {
            "latin": 0,
            "devanagari": 0,
            "arabic": 0,
            "cjk": 0,
            "other": 0,
        }
        for _, _, bucket, _, _ in cls.OTHER_SCRIPT_RANGES:
            counts[bucket] = 0

        for ch in text:
            if not ch.isalpha():
                continue
            cp = ord(ch)
            if ("a" <= ch.lower() <= "z") or (0x00C0 <= cp <= 0x024F):
                counts["latin"] += 1
            elif 0x0900 <= cp <= 0x097F:
                counts["devanagari"] += 1
            elif 0x0600 <= cp <= 0x06FF:
                counts["arabic"] += 1
            elif (0x4E00 <= cp <= 0x9FFF) or (0x3040 <= cp <= 0x30FF) or (0xAC00 <= cp <= 0xD7AF):
                counts["cjk"] += 1
            else:
                matched = False
                for _, _, bucket, start, end in cls.OTHER_SCRIPT_RANGES:
                    if start <= cp <= end:
                        counts[bucket] += 1
                        matched = True
                        break
                if not matched:
                    counts["other"] += 1
        return counts

    @classmethod
    def _result(
        cls,
        code: str,
        name: str,
        confidence: float,
        *,
        mixed: bool = False,
        detected: bool = True,
        method: str = "hybrid",
        notice: Optional[str] = None,
    ) -> Dict[str, Any]:
        supported = code in cls._supported_languages() and code not in {"uncertain", "unsupported", "mixed"}
        default_notice = None
        if not supported:
            default_notice = notice or (
                "The language is mixed, unsupported, or could not be verified as English. "
                "Automated moderation confidence is unavailable and human review is required."
            )
        return {
            "code": code,
            "name": name,
            "confidence": round(float(confidence), 4),
            "is_detected": detected and code not in {"unsupported", "uncertain"},
            "is_supported": supported,
            "is_mixed": mixed,
            "detection_method": method,
            "notice": default_notice,
        }

    @classmethod
    def _detect_devanagari(cls, cleaned: str) -> Dict[str, Any]:
        words = cls.DEVANAGARI_WORD_RE.findall(cleaned)
        word_set = set(words)

        hi_lex = float(len(word_set & cls.HI_DEVANAGARI_WORDS))
        mr_lex = float(len(word_set & cls.MR_DEVANAGARI_WORDS))
        ne_lex = float(len(word_set & cls.NE_DEVANAGARI_WORDS))
        sa_lex = float(len(word_set & cls.SA_DEVANAGARI_WORDS))

        mr_lex += 0.75 * sum(1 for w in words if cls.MR_SUFFIX_RE.match(w))
        if cls.MARATHI_STRICT_CHARS.search(cleaned):
            mr_lex += 2.0
        if cls.MARATHI_CHANDRA_CHARS.search(cleaned):
            mr_lex += 0.75
        if cls.SANSKRIT_VISARGA_RE.search(cleaned):
            sa_lex += 1.5

        ranked = cls._rank_devanagari(cleaned)
        probs = {code: float(prob) for code, prob in ranked} if ranked else {}

        # Check Nepali or Sanskrit first so we never assume all Devanagari is Hindi or Marathi.
        ne_score = ne_lex * 1.5 + probs.get("ne", 0.0) * 2.0
        sa_score = sa_lex * 1.5 + probs.get("sa", 0.0) * 2.0
        hi_score = hi_lex * 1.5 + probs.get("hi", 0.0) * 2.0
        mr_score = mr_lex * 1.5 + probs.get("mr", 0.0) * 2.0

        if (ne_lex >= 1.0 or probs.get("ne", 0.0) >= 0.70) and ne_score > max(hi_score, mr_score) + 0.30:
            conf = max(0.75, probs.get("ne", 0.80))
            return cls._result("ne", "Nepali", conf, method="devanagari_hybrid")

        if (sa_lex >= 1.0 or probs.get("sa", 0.0) >= 0.70) and sa_score > max(hi_score, mr_score) + 0.30:
            conf = max(0.75, probs.get("sa", 0.80))
            return cls._result("sa", "Sanskrit", conf, method="devanagari_hybrid")

        # Require either lexical cue difference or clear statistical separation between Hindi and Marathi.
        if hi_lex == 0.0 and mr_lex == 0.0 and abs(probs.get("hi", 0.0) - probs.get("mr", 0.0)) < 0.50:
            return cls._result(
                "uncertain",
                "Uncertain (Devanagari)",
                0.45,
                detected=False,
                method="devanagari_uncertain",
                notice="Devanagari script detected, but the exact language (Hindi/Marathi/other) is uncertain. Human review is required.",
            )

        if abs(hi_score - mr_score) < 0.25:
            return cls._result(
                "uncertain",
                "Uncertain (Devanagari)",
                0.45,
                detected=False,
                method="devanagari_uncertain",
                notice="Devanagari language signals are tied or ambiguous. Human review is required.",
            )

        if mr_score > hi_score:
            conf = max(0.80, min(0.99, probs.get("mr", 0.85)))
            return cls._result("mr", "Marathi", conf, method="devanagari_hybrid")

        conf = max(0.80, min(0.99, probs.get("hi", 0.85)))
        return cls._result("hi", "Hindi", conf, method="devanagari_hybrid")

    @classmethod
    def _detect_arabic_script(cls, cleaned: str) -> Dict[str, Any]:
        words = set(re.findall(r"[\u0600-\u06FF]+", cleaned))
        has_urdu_marker = bool(cls.URDU_MARKERS_RE.search(cleaned))
        urdu_lex = len(words & cls.URDU_WORDS)
        ranked = cls._rank_full(cleaned)
        top_code, top_prob = ranked[0] if ranked else (None, 0.0)

        if has_urdu_marker or urdu_lex >= 1 or top_code == "ur":
            return cls._result("ur", "Urdu", max(0.85, top_prob), method="arabic_hybrid")
        if top_code in {"ar", "fa"} and top_prob >= 0.45:
            return cls._result(top_code, cls.LANGUAGE_NAMES.get(top_code, "Arabic"), top_prob, method="arabic_hybrid")
        return cls._result("ar", "Arabic", 0.80, method="arabic_hybrid")

    @classmethod
    def _is_english_lexical_token(cls, token: str) -> bool:
        if token in cls.STRONG_ROMAN_INDIC_WORDS or token in cls.AMBIGUOUS_INDIC_WORDS:
            return False
        if token in cls.ENGLISH_FUNCTION_WORDS or token in cls.ENGLISH_COMMON_WORDS:
            return True
        if "'" in token:
            base = token.split("'", 1)[0]
            if base in cls.ENGLISH_FUNCTION_WORDS or base in cls.ENGLISH_COMMON_WORDS:
                return True
        return bool(cls.ENGLISH_MORPH_RE.match(token))

    @classmethod
    def _detect_latin_script(cls, cleaned: str) -> Dict[str, Any]:
        normalized_latin = cleaned.replace("-", " ").lower()
        tokens = re.findall(r"[a-z]+(?:'[a-z]+)?", normalized_latin)
        if not tokens:
            return cls._result(
                "unsupported",
                "Unknown / Unsupported",
                0.30,
                detected=False,
                method="latin_empty",
            )

        strong_hindi_hits = [t for t in tokens if t in cls.STRONG_ROMAN_HINDI_WORDS]
        strong_marathi_hits = [t for t in tokens if t in cls.STRONG_ROMAN_MARATHI_WORDS]
        strong_indic_hits = strong_hindi_hits + strong_marathi_hits
        ambiguous_indic_hits = [t for t in tokens if t in cls.AMBIGUOUS_INDIC_WORDS]
        english_lex_hits = [t for t in tokens if cls._is_english_lexical_token(t)]
        # Exclude tokens shared with ambiguous Romanized Indic when counting purely English signals
        pure_english_hits = [
            t for t in tokens
            if (t in cls.ENGLISH_FUNCTION_WORDS or t in cls.ENGLISH_COMMON_WORDS or cls.ENGLISH_MORPH_RE.match(t))
            and t not in cls.STRONG_ROMAN_INDIC_WORDS
        ]

        ranked = cls._rank_full(cleaned)
        top_code, top_prob = ranked[0] if ranked else (None, 0.0)
        second_prob = ranked[1][1] if ranked and len(ranked) > 1 else 0.0
        margin = top_prob - second_prob
        prob_map = {code: float(prob) for code, prob in ranked} if ranked else {}
        en_stat_prob = prob_map.get("en", 0.0)

        # 1. Hinglish & Romanized Indic check.
        # Guard against single ambiguous tokens ("main", "ho", "h", "kar") in ordinary English:
        # require either >=2 unambiguous Romanized Indic markers, OR 1 unambiguous marker paired
        # with contextual Indic evidence / non-English statistical signal.
        total_indic_signals = len(strong_indic_hits) + len(ambiguous_indic_hits)
        strong_unique = len(set(strong_indic_hits))
        has_indic_phrase = (
            strong_unique >= 2
            or (
                strong_unique == 1
                and (
                    total_indic_signals >= 2
                    or en_stat_prob < 0.25
                    or len(tokens) <= 4
                )
                and not (top_code == "en" and top_prob >= 0.70 and len(pure_english_hits) >= 2)
            )
            or (
                len(ambiguous_indic_hits) >= 3
                and len(english_lex_hits) == 0
                and top_code != "en"
            )
        )

        if has_indic_phrase:
            if len(english_lex_hits) >= 1:
                return cls._result(
                    "hinglish",
                    "Hinglish (Code-Mixed)",
                    0.85,
                    mixed=True,
                    method="latin_hinglish_rule",
                    notice="Code-mixed Hinglish detected; English moderation confidence is unavailable and human review is required.",
                )
            roman_name = (
                "Romanized Marathi"
                if len(strong_marathi_hits) > len(strong_hindi_hits)
                else "Romanized Hindi"
            )
            return cls._result(
                "romanized_indic",
                roman_name,
                0.85,
                mixed=False,
                method="latin_romanized_indic",
                notice=f"{roman_name} detected; English moderation confidence is unavailable and human review is required.",
            )

        # 2. Check known non-English Latin lexical matches (helps short sentences & fallback)
        token_set = set(tokens)
        spanish_hits = len(token_set & cls.SPANISH_WORDS)
        french_hits = len(token_set & cls.FRENCH_WORDS)
        german_hits = len(token_set & cls.GERMAN_WORDS)

        if spanish_hits >= 2 and spanish_hits > len(pure_english_hits):
            return cls._result("es", "Spanish", max(0.80, prob_map.get("es", 0.80)), method="latin_lexical")
        if french_hits >= 2 and french_hits > len(pure_english_hits):
            return cls._result("fr", "French", max(0.80, prob_map.get("fr", 0.80)), method="latin_lexical")
        if german_hits >= 2 and german_hits > len(pure_english_hits):
            return cls._result("de", "German", max(0.80, prob_map.get("de", 0.80)), method="latin_lexical")

        # 3. Statistical path with positive English verification (no ASCII-to-English fallback!)
        if ranked is not None:
            if top_code == "zxx":
                return cls._result(
                    "unsupported",
                    "Unknown / Unsupported",
                    0.35,
                    detected=False,
                    method="py3langid_nonlinguistic",
                )

            foreign_lex_max = max(spanish_hits, french_hits, german_hits)

            # Strong statistical English with at least minimal English lexical grounding
            en_verified_conf = None
            en_verified_method = None
            if top_code == "en":
                if top_prob >= 0.65 and margin >= 0.25 and (len(pure_english_hits) >= 1 or len(tokens) >= 3):
                    en_verified_conf, en_verified_method = top_prob, "py3langid_en"
                elif len(pure_english_hits) >= 2 and foreign_lex_max == 0:
                    en_verified_conf, en_verified_method = max(0.75, top_prob), "py3langid_short_en"
                elif len(tokens) >= 2 and len(pure_english_hits) >= 1 and margin >= 0.02 and foreign_lex_max == 0:
                    en_verified_conf, en_verified_method = max(0.70, top_prob), "py3langid_short_en"

            if en_verified_conf is not None:
                # Reject bilingual Latin posts (e.g. English intro + non-English sentence)
                segments = [seg.strip() for seg in re.split(r"[.!?\n]+", cleaned) if len(seg.strip()) >= 20]
                if len(segments) > 1:
                    for seg in segments:
                        seg_tokens = re.findall(r"[a-z]+(?:'[a-z]+)?", seg.replace("-", " ").lower())
                        if len(seg_tokens) < 3:
                            continue
                        seg_set = set(seg_tokens)
                        if (
                            len(seg_set & cls.SPANISH_WORDS) >= 2
                            or len(seg_set & cls.FRENCH_WORDS) >= 2
                            or len(seg_set & cls.GERMAN_WORDS) >= 2
                        ):
                            return cls._result(
                                "mixed",
                                "Mixed-Language",
                                0.80,
                                mixed=True,
                                method="multi_sentence_mixed",
                                notice="Mixed languages detected across sentences. English moderation confidence is unavailable and human review is required.",
                            )
                        seg_ranked = cls._rank_full(seg)
                        seg_top, seg_prob = seg_ranked[0] if seg_ranked else (None, 0.0)
                        if seg_top and seg_top not in {"en", "zxx"} and seg_top in cls.LANGUAGE_NAMES and seg_prob >= 0.70:
                            return cls._result(
                                "mixed",
                                "Mixed-Language",
                                0.80,
                                mixed=True,
                                method="multi_sentence_mixed",
                                notice="Mixed languages detected across sentences. English moderation confidence is unavailable and human review is required.",
                            )
                return cls._result("en", "English", en_verified_conf, method=en_verified_method or "py3langid_en")

            # Single verified English word (>=3 chars) not strongly claimed by another language
            if (
                len(tokens) == 1
                and len(tokens[0]) >= 3
                and len(pure_english_hits) == 1
                and top_prob < 0.50
            ):
                return cls._result("en", "English", 0.72, method="single_token_english")

            # Short 2-3 word English phrases where byte n-grams scatter probability across 142 languages
            en_ratio = len(pure_english_hits) / len(tokens)
            if (
                len(tokens) <= 4
                and len(pure_english_hits) >= 2
                and en_ratio >= 0.60
                and foreign_lex_max == 0
                and (top_code == "en" or top_prob < 0.45)
            ):
                return cls._result("en", "English", max(0.72, en_stat_prob), method="short_phrase_english")

            # Confident non-English Latin language
            if top_code and top_code not in {"en", "zxx"} and (top_prob >= 0.45 or (top_code in cls.LANGUAGE_NAMES and top_prob >= 0.35 and margin >= 0.15)):
                lang_name = cls.LANGUAGE_NAMES.get(top_code, f"Non-English ({top_code})")
                return cls._result(top_code, lang_name, top_prob, method="py3langid_other")

            return cls._result(
                "uncertain",
                "Uncertain Language",
                min(0.49, max(0.20, top_prob)),
                detected=False,
                method="latin_uncertain",
                notice="The language of this submission could not be verified reliably as English. Human review is required.",
            )

        # 4. Conservative fallback when py3langid is unavailable: NEVER blindly assume English
        en_ratio = len(pure_english_hits) / len(tokens)
        func_hits = len(token_set & cls.ENGLISH_FUNCTION_WORDS)
        if (len(pure_english_hits) >= 2 and func_hits >= 1 and en_ratio >= 0.50) or (
            len(tokens) == 1 and len(tokens[0]) >= 3 and len(pure_english_hits) == 1
        ):
            return cls._result("en", "English", 0.75, method="conservative_en_fallback")

        return cls._result(
            "uncertain",
            "Uncertain Language",
            0.35,
            detected=False,
            method="conservative_uncertain_fallback",
            notice="Statistical language detector unavailable and English verification was inconclusive. Human review is required.",
        )

    @classmethod
    def detect_language(cls, text: str) -> Dict[str, Any]:
        if not text or not text.strip():
            return cls._result("en", "English", 1.0, method="empty_passthrough")

        cleaned = cls._prepare_for_detection(text)
        counts = cls._script_counts(cleaned)
        total_alpha = sum(counts.values())

        if total_alpha == 0:
            return cls._result(
                "unsupported",
                "Unknown / Unsupported",
                0.30,
                detected=False,
                method="non_linguistic",
                notice="No recognizable alphabetic text remained after removing URLs, mentions, emojis, and symbols. Human review is required.",
            )

        non_zero_scripts = sorted(
            ((bucket, cnt) for bucket, cnt in counts.items() if cnt > 0),
            key=lambda item: item[1],
            reverse=True,
        )

        # Cross-script mixed content check (e.g., Devanagari + Latin words, even in longer posts)
        if len(non_zero_scripts) >= 2:
            secondary_count = non_zero_scripts[1][1]
            if secondary_count >= 6 or (secondary_count >= 2 and (secondary_count / total_alpha) >= 0.15):
                return cls._result(
                    "mixed",
                    "Mixed-Language",
                    0.85,
                    mixed=True,
                    method="cross_script_mixed",
                    notice="Mixed scripts detected in this submission. English moderation confidence is unavailable and human review is required.",
                )

        dominant_script, _ = non_zero_scripts[0]

        if dominant_script == "devanagari":
            return cls._detect_devanagari(cleaned)
        if dominant_script == "arabic":
            return cls._detect_arabic_script(cleaned)
        if dominant_script == "cjk":
            ranked = cls._rank_full(cleaned)
            top_code, top_prob = ranked[0] if ranked else ("zh", 0.90)
            if top_code in {"zh", "ja", "ko"}:
                return cls._result(top_code, cls.LANGUAGE_NAMES[top_code], max(0.85, top_prob), method="cjk_hybrid")
            return cls._result("zh", "Chinese / CJK", 0.85, method="cjk_hybrid")

        if dominant_script == "latin":
            return cls._detect_latin_script(cleaned)

        for code, name, bucket, _, _ in cls.OTHER_SCRIPT_RANGES:
            if dominant_script == bucket:
                ranked = cls._rank_full(cleaned)
                if ranked and ranked[0][0] in cls.LANGUAGE_NAMES and ranked[0][1] >= 0.60:
                    det_code = ranked[0][0]
                    return cls._result(det_code, cls.LANGUAGE_NAMES[det_code], ranked[0][1], method="other_script_hybrid")
                return cls._result(code, name, 0.85, method="other_script_rule")

        return cls._result(
            "unsupported",
            "Unknown / Unsupported",
            0.35,
            detected=False,
            method="unknown_script",
        )

    @staticmethod
    def split_text_chunks(text: str, max_chars: int = 512) -> List[str]:
        """Split text into chunks at whitespace boundaries up to max_chars."""
        remaining = (text or "").strip()
        if not remaining:
            return []
        if len(remaining) <= max_chars:
            return [remaining]

        chunks: List[str] = []
        while len(remaining) > max_chars:
            split_at = remaining.rfind(" ", 0, max_chars + 1)
            if split_at <= 0:
                split_at = max_chars
            chunk = remaining[:split_at].strip()
            if chunk:
                chunks.append(chunk)
            remaining = remaining[split_at:].strip()
        if remaining:
            chunks.append(remaining)
        return chunks

    @classmethod
    def verify_chunks_language(
        cls,
        text: str,
        base_lang: Dict[str, Any],
        chunk_size: int = 512,
    ) -> Dict[str, Any]:
        """Re-check individual chunks of long text so bilingual sections cannot bypass review."""
        if not base_lang.get("is_supported", True) or not text:
            return base_lang

        chunks = cls.split_text_chunks(text, max_chars=chunk_size)
        if len(chunks) <= 1:
            return base_lang

        for chunk in chunks:
            cleaned_chunk = cls._prepare_for_detection(chunk)
            alpha_count = sum(1 for ch in cleaned_chunk if ch.isalpha())
            if alpha_count < 4:
                continue
            chunk_lang = cls.detect_language(chunk)
            if not chunk_lang.get("is_supported", True):
                chunk_name = chunk_lang.get("name") or chunk_lang.get("code") or "Unsupported"
                return cls._result(
                    "mixed",
                    f"Mixed-Language ({chunk_name})",
                    0.80,
                    mixed=True,
                    method="chunk_language_guard",
                    notice=(
                        f"A section of this long submission was detected as {chunk_name} "
                        "and is not verified for the English moderation model. Human review is required."
                    ),
                )
        return base_lang
