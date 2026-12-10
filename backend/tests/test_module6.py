import unittest
from app.core.config import settings
from app.services.moderation_engine import moderation_engine


class TestModule6ContentModeration(unittest.TestCase):
    def setUp(self):
        self._orig_auto_mod = settings.ENABLE_AUTO_MODERATION
        settings.ENABLE_AUTO_MODERATION = True

    def tearDown(self):
        settings.ENABLE_AUTO_MODERATION = self._orig_auto_mod

    def test_normal_high_confidence_path(self):
        pred = {"predicted_class": "Normal", "confidence": 0.95, "is_low_confidence": False}
        res = moderation_engine.process_moderation(pred)
        self.assertEqual(res["recommendation"], "Publish")
        self.assertEqual(res["final_status"], "APPROVED")

    def test_offensive_high_confidence_path(self):
        pred = {"predicted_class": "Offensive", "confidence": 0.90, "is_low_confidence": False}
        res = moderation_engine.process_moderation(pred)
        self.assertEqual(res["recommendation"], "Block")
        self.assertEqual(res["final_status"], "BLOCKED")

    def test_hateful_high_confidence_path(self):
        pred = {"predicted_class": "Hate Speech", "confidence": 0.92, "is_low_confidence": False}
        res = moderation_engine.process_moderation(pred)
        self.assertEqual(res["recommendation"], "Block")
        self.assertEqual(res["final_status"], "BLOCKED")

    def test_low_confidence_path(self):
        pred = {"predicted_class": "Hate Speech", "confidence": 0.40, "is_low_confidence": True}
        res = moderation_engine.process_moderation(pred)
        self.assertEqual(res["recommendation"], "Manual Review")
        self.assertEqual(res["final_status"], "FLAGGED_FOR_REVIEW")

    def test_unsupported_language_path(self):
        pred = {"predicted_class": "Normal", "confidence": 0.90, "is_low_confidence": False}
        lang_info = {"is_supported": False, "code": "unsupported"}
        res = moderation_engine.process_moderation(pred, lang_info=lang_info)
        self.assertEqual(res["recommendation"], "Manual Review")
        self.assertEqual(res["final_status"], "FLAGGED_FOR_REVIEW")

    def test_provisional_gate_disables_auto_publish_and_block(self):
        settings.ENABLE_AUTO_MODERATION = False
        for pred in (
            {"predicted_class": "Normal", "confidence": 0.98, "is_low_confidence": False},
            {"predicted_class": "Hate Speech", "confidence": 0.95, "is_low_confidence": False},
            {"predicted_class": "Offensive", "confidence": 0.95, "is_low_confidence": False},
        ):
            res = moderation_engine.process_moderation(pred)
            self.assertEqual(res["recommendation"], "Manual Review")
            self.assertEqual(res["final_status"], "FLAGGED_FOR_REVIEW")


if __name__ == "__main__":
    unittest.main()
