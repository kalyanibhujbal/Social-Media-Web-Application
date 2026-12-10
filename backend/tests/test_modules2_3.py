import unittest
from unittest.mock import patch
from app.services.preprocessing import TextPreprocessor
from app.services.lang_detect import LanguageDetector
from app.services.moderation_engine import moderation_engine
from app.core.config import settings

class TestModules2And3(unittest.TestCase):

    def setUp(self):
        self._supported_languages = settings.MODERATION_SUPPORTED_LANGUAGES
        settings.MODERATION_SUPPORTED_LANGUAGES = "en"

    def tearDown(self):
        settings.MODERATION_SUPPORTED_LANGUAGES = self._supported_languages

    def test_preprocessing_distinction(self):
        raw = "<script>alert(1)</script>Check out https://example.com by @user123 #StopHate 😀 sooooo good!"
        res = TextPreprocessor.process(raw)

        self.assertEqual(res["raw_text"], raw)
        self.assertNotIn("<script>", res["display_text"])
        self.assertIn("[URL]", res["model_text"])
        self.assertIn("@USER", res["model_text"])
        self.assertIn("StopHate", res["model_text"])
        self.assertIn("grinning_face", res["model_text"])
        self.assertIn("soo good", res["model_text"])

    def test_english_detection(self):
        text = "This is a clean English sentence for content moderation."
        res = LanguageDetector.detect_language(text)
        self.assertEqual(res["code"], "en")
        self.assertTrue(res["is_supported"])

    def test_hindi_devanagari_detection(self):
        text = "यह एक हिंदी पाठ्य सामग्री है।"
        res = LanguageDetector.detect_language(text)
        self.assertEqual(res["code"], "hi")
        self.assertEqual(res["name"], "Hindi")
        self.assertFalse(res["is_supported"])

    def test_marathi_detection(self):
        for text in (
            "हा एक मराठी मजकूर आहे. बाळ आणि ॲप.",
            "मी आज घरी जात आहे.",
            "तुम्ही कसे आहात?",
            "हा खूप सुंदर कार्यक्रम आहे.",
        ):
            with self.subTest(text=text):
                res = LanguageDetector.detect_language(text)
                self.assertEqual(res["code"], "mr")
                self.assertEqual(res["name"], "Marathi")
                self.assertFalse(res["is_supported"])

    def test_devanagari_does_not_assume_all_are_hindi_or_marathi(self):
        ne_res = LanguageDetector.detect_language("म यो देशलाई माया गर्छु।")
        self.assertEqual(ne_res["code"], "ne")
        self.assertFalse(ne_res["is_supported"])

        sa_res = LanguageDetector.detect_language("मम नाम रामः अस्ति।")
        self.assertEqual(sa_res["code"], "sa")
        self.assertFalse(sa_res["is_supported"])

        loanword_hi = LanguageDetector.detect_language("यह हिंदी ॲप बहुत अच्छा है।")
        self.assertEqual(loanword_hi["code"], "hi")
        self.assertFalse(loanword_hi["is_supported"])

    def test_urdu_detection(self):
        text = "یہ ایک اردو متن ہے۔"
        res = LanguageDetector.detect_language(text)
        self.assertEqual(res["code"], "ur")
        self.assertEqual(res["name"], "Urdu")
        self.assertFalse(res["is_supported"])

    def test_detected_non_english_text_is_routed_for_human_review(self):
        detected = LanguageDetector.detect_language("यह एक हिंदी पाठ्य सामग्री है।")
        self.assertTrue(detected["is_detected"])
        self.assertFalse(detected["is_supported"])
        prediction = {"label": "Normal", "confidence": 0.95, "is_low_confidence": False}
        self.assertEqual(moderation_engine.determine_action(prediction, lang_info=detected), "FLAGGED_FOR_REVIEW")

    def test_hinglish_romanized_indic_and_ambiguous_english_distinction(self):
        # Genuine code-mixed Hinglish (Romanized Hindi + English words)
        hinglish = LanguageDetector.detect_language("Tum bahut stupid ho, mujhe tumse baat nahi karni.")
        self.assertEqual(hinglish["code"], "hinglish")
        self.assertTrue(hinglish["is_mixed"])
        self.assertFalse(hinglish["is_supported"])

        # Pure Romanized Indic without English words
        rom_hi = LanguageDetector.detect_language("bhai yeh kya ho raha hai kaise ho aap")
        self.assertEqual(rom_hi["code"], "romanized_indic")
        self.assertFalse(rom_hi["is_mixed"])
        self.assertFalse(rom_hi["is_supported"])

        rom_mr = LanguageDetector.detect_language("Mala khup anand jhala ahe aaj.")
        self.assertEqual(rom_mr["code"], "romanized_indic")
        self.assertEqual(rom_mr["name"], "Romanized Marathi")
        self.assertFalse(rom_mr["is_mixed"])
        self.assertFalse(rom_mr["is_supported"])

        # Ordinary English containing ambiguous tokens ("main", "ho", "h", "kar", "hi")
        for en_text in (
            "The main issue is still unresolved.",
            "We saw a ho scale train and kar race.",
            "Please meet me in H block.",
            "Hi there! Thank you!",
        ):
            with self.subTest(en_text=en_text):
                res = LanguageDetector.detect_language(en_text)
                self.assertEqual(res["code"], "en")
                self.assertTrue(res["is_supported"])

    def test_urls_mentions_emojis_gibberish_and_conservative_fallback(self):
        hi_with_noise = LanguageDetector.detect_language("@user123 https://example.com 😀 यह हिंदी पोस्ट है 😀")
        self.assertEqual(hi_with_noise["code"], "hi")
        self.assertFalse(hi_with_noise["is_supported"])

        en_with_noise = LanguageDetector.detect_language("@user123 https://example.com 😀 Good morning everyone!")
        self.assertEqual(en_with_noise["code"], "en")
        self.assertTrue(en_with_noise["is_supported"])

        emoji_url_only = LanguageDetector.detect_language("😀😀😀 https://example.com @user123")
        self.assertFalse(emoji_url_only["is_supported"])
        self.assertFalse(emoji_url_only["is_detected"])

        gibberish = LanguageDetector.detect_language("asdfgh qwerty zxcvb")
        self.assertFalse(gibberish["is_supported"])

        short_ambiguous = LanguageDetector.detect_language("ok")
        self.assertFalse(short_ambiguous["is_supported"])

        # Conservative fallback when py3langid is unavailable must not assume unknown Latin is English
        with patch.object(LanguageDetector, "_rank_full", return_value=None):
            unknown_fallback = LanguageDetector.detect_language("zxqv plok mnjh ytrw")
            self.assertEqual(unknown_fallback["code"], "uncertain")
            self.assertFalse(unknown_fallback["is_supported"])
            en_fallback = LanguageDetector.detect_language("The main issue is still unresolved.")
            self.assertEqual(en_fallback["code"], "en")
            self.assertTrue(en_fallback["is_supported"])

    def test_empty_input(self):
        res = TextPreprocessor.process("")
        self.assertEqual(res["model_text"], "")
        lang = LanguageDetector.detect_language("")
        self.assertEqual(lang["code"], "en")

    def test_extremely_long_input(self):
        long_text = "Word " * 500
        res = TextPreprocessor.process(long_text)
        self.assertGreater(res["char_count"], 2000)

    def test_unicode_nfkc_normalization(self):
        text = "Ｈｅｌｌｏ Ｗｏｒｌｄ"  # Fullwidth Unicode characters
        res = TextPreprocessor.process(text)
        self.assertEqual(res["model_text"], "Hello World")

    def test_unsupported_language_policy_routing(self):
        unsupported_lang = {
            "code": "unsupported",
            "name": "Unknown",
            "confidence": 0.30,
            "is_supported": False,
            "notice": "Language support is limited for this input. Manual review may be required."
        }
        pred = {"label": "Normal", "confidence": 0.95, "is_low_confidence": False}
        action = moderation_engine.determine_action(pred, lang_info=unsupported_lang)
        self.assertEqual(action, "FLAGGED_FOR_REVIEW")

if __name__ == "__main__":
    unittest.main()
