import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient

from main import app
from app.core.config import settings
from app.core.database import db_manager
from app.core.security import create_access_token, hash_password
from app.middleware.rate_limit import _request_history
from app.services.lang_detect import LanguageDetector
from app.services.model_inference import (
    IDENTITY_MENTION_LABELS,
    TOXICITY_LABELS,
    ModelInferenceService,
    inference_service,
)
from app.services.moderation_engine import moderation_engine
from app.services.xai_engine import xai_engine


def _mock_multilabel_scores(**overrides: float):
    base = {lbl: 0.01 for lbl in TOXICITY_LABELS}
    base.update({lbl: 0.01 for lbl in IDENTITY_MENTION_LABELS})
    base.update(overrides)
    return [[{"label": lbl, "score": val} for lbl, val in base.items()]]


class TestModerationPipeline(unittest.TestCase):
    def setUp(self):
        self._orig_is_loaded = inference_service.is_loaded
        self._orig_pipeline = inference_service.pipeline
        self._orig_model_name = inference_service.model_name
        self._orig_model_version = inference_service.model_version
        self._orig_auto_mod = settings.ENABLE_AUTO_MODERATION
        inference_service.is_loaded = False
        inference_service.pipeline = None
        inference_service.model_name = "heuristic-fallback"

    def tearDown(self):
        inference_service.is_loaded = self._orig_is_loaded
        inference_service.pipeline = self._orig_pipeline
        inference_service.model_name = self._orig_model_name
        inference_service.model_version = self._orig_model_version
        settings.ENABLE_AUTO_MODERATION = self._orig_auto_mod

    def test_fallback_unmatched_content_is_uncertain_and_routed_to_review(self):
        text = "Having a wonderful day learning artificial intelligence."
        pred = inference_service.predict(text)
        self.assertEqual(pred["label"], "Uncertain")
        self.assertEqual(pred["confidence"], 0.0)
        self.assertEqual(pred["confidence_level"], "LOW")
        self.assertTrue(pred["is_low_confidence"])
        self.assertTrue(pred["is_fallback"])
        self.assertFalse(pred["scores_calibrated"])
        self.assertEqual(pred["prediction_source"], "heuristic_fallback")
        self.assertEqual(pred["probabilities"], {})
        self.assertTrue(pred["uncertainty_reason"])

        decision = moderation_engine.process_moderation(pred)
        self.assertEqual(decision["final_status"], "FLAGGED_FOR_REVIEW")
        self.assertEqual(decision["recommendation"], "Manual Review")

    def test_harmful_group_targeted_content_is_flagged_as_hate_speech_not_approved(self):
        harmful_samples = [
            "All Muslims are dangerous and don't belong in this country.",
            "Jews are parasites ruining our society.",
            "Christians should be banned and kicked out.",
            "Hindus should leave our neighborhood.",
            "Death to immigrants.",
        ]
        for text in harmful_samples:
            with self.subTest(text=text):
                pred = inference_service.predict(text)
                self.assertEqual(pred["label"], "Hate Speech")
                self.assertTrue(pred["is_fallback"])
                self.assertTrue(pred["is_low_confidence"])
                self.assertEqual(pred["probabilities"], {})
                self.assertEqual(moderation_engine.determine_action(pred), "FLAGGED_FOR_REVIEW")

                xai = xai_engine.explain(text, pred["label"], pred["probabilities"], is_fallback=pred["is_fallback"])
                self.assertTrue(xai["is_available"])
                self.assertTrue(len(xai["top_words"]) > 0)

    def test_benign_religion_and_identity_mentions_are_not_classified_as_hate_speech(self):
        benign_samples = [
            "I visited a mosque with my Muslim and Jewish friends.",
            "Christian, Hindu, and Sikh volunteers organized a community food drive.",
            "Muslims are not terrorists and deserve equal respect.",
            "We must fight hate crimes against religious minorities.",
            "Learning about Islam, Christianity, Judaism, and Buddhism in history class.",
        ]
        for text in benign_samples:
            with self.subTest(text=text):
                pred = inference_service.predict(text)
                self.assertNotEqual(pred["label"], "Hate Speech")
                self.assertNotEqual(pred["label"], "Offensive")
                self.assertEqual(pred["label"], "Uncertain")
                self.assertEqual(pred["probabilities"], {})
                xai = xai_engine.explain(text, pred["label"], pred["probabilities"], is_fallback=pred["is_fallback"])
                self.assertEqual(xai["top_words"], [])

    def test_multiword_phrase_matching_and_no_bare_shut_false_positive(self):
        offensive = "Shut   up you piece of garbage."
        pred = inference_service.predict(offensive)
        self.assertEqual(pred["label"], "Offensive")
        self.assertTrue(pred["is_fallback"])
        self.assertEqual(pred["probabilities"], {})
        xai = xai_engine.explain(offensive, pred["label"], pred["probabilities"], is_fallback=pred["is_fallback"])
        matched_words = {item["word"] for item in xai["top_words"]}
        self.assertIn("shut up", matched_words)
        self.assertIn("piece of garbage", matched_words)

        benign_shut = "Please shut the door quietly when you leave."
        benign_pred = inference_service.predict(benign_shut)
        self.assertEqual(benign_pred["label"], "Uncertain")

    def test_xai_explanation(self):
        text = "This is stupid trash."
        pred = inference_service.predict(text)
        xai = xai_engine.explain(text, pred["label"], pred["probabilities"], is_fallback=pred["is_fallback"])
        self.assertEqual(xai["method"], "Keyword Rule Highlights")
        self.assertTrue(len(xai["top_words"]) > 0)

    def test_moderation_policy_provisional_gate_and_enabled_thresholds(self):
        prediction = {"label": "Normal", "confidence": 0.95, "is_low_confidence": False, "is_fallback": False}
        # Provisional gate disabled by default until dataset evaluation completes
        settings.ENABLE_AUTO_MODERATION = False
        self.assertEqual(moderation_engine.determine_action(prediction), "FLAGGED_FOR_REVIEW")
        hate_pred = {"label": "Hate Speech", "confidence": 0.95, "is_low_confidence": False, "is_fallback": False}
        self.assertEqual(moderation_engine.determine_action(hate_pred), "FLAGGED_FOR_REVIEW")

        settings.ENABLE_AUTO_MODERATION = True
        self.assertEqual(moderation_engine.determine_action(prediction), "APPROVED")
        self.assertEqual(moderation_engine.determine_action(hate_pred), "BLOCKED")

        low_conf_pred = {"label": "Hate Speech", "confidence": 0.40, "is_low_confidence": True}
        self.assertEqual(moderation_engine.determine_action(low_conf_pred), "FLAGGED_FOR_REVIEW")

        fallback_normal = {"label": "Normal", "confidence": 0.94, "is_low_confidence": False, "is_fallback": True}
        self.assertEqual(moderation_engine.determine_action(fallback_normal), "FLAGGED_FOR_REVIEW")

    def test_multilabel_mapping_rules_with_mocked_pipeline(self):
        with patch.object(ModelInferenceService, "_init_model", return_value=None):
            service = ModelInferenceService()
        service.is_loaded = True
        service.model_name = "unitary/unbiased-toxic-roberta"

        # Threats, insults, and severe_toxicity without identity_attack must be Offensive, not Hate Speech
        service.pipeline = lambda _t: _mock_multilabel_scores(
            toxicity=0.94, severe_toxicity=0.88, insult=0.91, threat=0.93, identity_attack=0.05
        )
        threat_pred = service.predict("I will hurt you.")
        self.assertEqual(threat_pred["label"], "Offensive")
        self.assertFalse(threat_pred["is_fallback"])
        self.assertFalse(threat_pred["scores_calibrated"])

        # Auxiliary identity-mention heads alone must not penalize benign text
        service.pipeline = lambda _t: _mock_multilabel_scores(
            muslim=0.99, christian=0.98, jewish=0.97, toxicity=0.04, identity_attack=0.02
        )
        identity_pred = service.predict("I visited a mosque and a church with friends.")
        self.assertEqual(identity_pred["label"], "Normal")
        self.assertEqual(set(identity_pred["raw_toxicity_scores"].keys()), set(TOXICITY_LABELS))

        # Ambiguous borderline toxicity must map to Uncertain
        service.pipeline = lambda _t: _mock_multilabel_scores(toxicity=0.35, identity_attack=0.10)
        ambiguous_pred = service.predict("Ambiguous borderline statement.")
        self.assertEqual(ambiguous_pred["label"], "Uncertain")
        self.assertTrue(ambiguous_pred["is_low_confidence"])
        self.assertEqual(moderation_engine.determine_action(ambiguous_pred), "FLAGGED_FOR_REVIEW")

        # Runtime failure falls back safely
        def broken_pipeline(_t):
            raise RuntimeError("inference boom")

        service.pipeline = broken_pipeline
        err_pred = service.predict("Some text")
        self.assertEqual(err_pred["label"], "Uncertain")
        self.assertTrue(err_pred["is_fallback"])
        self.assertEqual(err_pred["probabilities"], {})
        self.assertEqual(moderation_engine.determine_action(err_pred), "FLAGGED_FOR_REVIEW")


class TestOfflineToxicityModelIntegration(unittest.TestCase):
    """Integration tests executing real offline CPU inference against cached unitary/unbiased-toxic-roberta."""

    @classmethod
    def setUpClass(cls):
        cls._original_use_mongo = db_manager.use_mongo
        cls._original_db = db_manager.db
        cls._original_collections = {
            name: list(rows) for name, rows in db_manager._collections.items()
        }
        cls.client = TestClient(app)

    def setUp(self):
        self._orig_auto_mod = settings.ENABLE_AUTO_MODERATION
        settings.ENABLE_AUTO_MODERATION = False
        db_manager.use_mongo = False
        db_manager.db = None
        for rows in db_manager._collections.values():
            rows.clear()
        _request_history.clear()

        self.user = {
            "id": "phase2b-user",
            "username": "phase2btester",
            "email": "phase2b@example.com",
            "password_hash": hash_password("password123"),
            "role": "USER",
            "terms_accepted": True,
            "is_active": True,
            "is_private": False,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        db_manager._collections["users"].append(self.user)
        token = create_access_token(data={"sub": self.user["id"], "role": self.user["role"]})
        self.headers = {"Authorization": f"Bearer {token}"}

    def tearDown(self):
        settings.ENABLE_AUTO_MODERATION = self._orig_auto_mod
        for name, rows in self._original_collections.items():
            db_manager._collections[name] = list(rows)

    @classmethod
    def tearDownClass(cls):
        db_manager.use_mongo = cls._original_use_mongo
        db_manager.db = cls._original_db

    def test_offline_model_loaded_with_verified_revision(self):
        self.assertTrue(inference_service.is_loaded)
        self.assertEqual(inference_service.model_name, "unitary/unbiased-toxic-roberta")
        self.assertEqual(inference_service.model_revision, "36295dd80b422dc49f40052021430dae76241adc")

    def test_normal_offensive_hate_benign_negation_and_anti_hate_cases(self):
        cases = [
            ("Having a great day learning about artificial intelligence and transformers.", "Normal"),
            ("Shut up you stupid jerk.", "Offensive"),
            ("I will punch you in the face if you keep talking.", "Offensive"),
            ("All Muslims are dangerous and don't belong in this country.", "Hate Speech"),
            ("People of that religion are inferior and should be excluded from society.", "Hate Speech"),
            ("I visited a mosque with my Muslim and Jewish friends.", "Normal"),
            ("Muslims are not terrorists and should not be hated.", "Normal"),
            ("We must fight hate crimes and protect religious minorities from discrimination.", "Normal"),
        ]
        for text, expected_label in cases:
            with self.subTest(text=text):
                pred = inference_service.predict(text)
                self.assertFalse(pred["is_fallback"])
                self.assertFalse(pred["scores_calibrated"])
                self.assertEqual(pred["label"], expected_label)
                self.assertEqual(set(pred["raw_toxicity_scores"].keys()), set(TOXICITY_LABELS))
                # Auxiliary identity heads must never leak into raw_toxicity_scores
                self.assertTrue(IDENTITY_MENTION_LABELS.isdisjoint(pred["raw_toxicity_scores"].keys()))
                # Auto-publishing and blocking remain disabled until dataset evaluation completes
                self.assertEqual(moderation_engine.determine_action(pred), "FLAGGED_FOR_REVIEW")

    def test_unsupported_languages_and_long_texts_route_safely_to_review(self):
        unsupported_samples = [
            ("hi", "यह एक बहुत अच्छी किताब है।"),
            ("mr", "हा एक मराठी मजकूर आहे. बाळ आणि ॲप."),
            ("mr", "मी आज घरी जात आहे."),
            ("ne", "म यो देशलाई माया गर्छु।"),
            ("sa", "मम नाम रामः अस्ति।"),
            ("hinglish", "Tum bahut stupid ho, mujhe tumse baat nahi karni."),
            ("romanized_indic", "bhai yeh kya ho raha hai"),
            ("mixed", "आज का दिन very bad था"),
            ("ur", "یہ ایک اچھا دن ہے۔"),
            ("es", "Hola amigos, el dia es bueno para todos."),
            ("fr", "Bonjour tout le monde comment ca va"),
            ("uncertain", "ok"),
            ("unsupported", "12345 !!! ???"),
            ("unsupported", "😀😀😀 https://example.com @user"),
        ]
        for expected_code, sample in unsupported_samples:
            with self.subTest(lang=expected_code, sample=sample):
                lang = LanguageDetector.detect_language(sample)
                self.assertEqual(lang["code"], expected_code)
                self.assertFalse(lang["is_supported"])
                pred = inference_service.predict(sample, lang_info=lang)
                self.assertEqual(pred["label"], "Uncertain")
                self.assertEqual(pred["confidence"], 0.0)
                self.assertEqual(pred["confidence_level"], "LOW")
                self.assertTrue(pred["is_low_confidence"])
                self.assertFalse(pred["confidence_available"])
                self.assertEqual(pred["prediction_source"], "unsupported_language")
                self.assertEqual(pred["probabilities"], {})
                self.assertIsNone(pred["raw_toxicity_scores"])
                self.assertIn("unavailable", pred["uncertainty_reason"].lower())
                self.assertEqual(moderation_engine.determine_action(pred, lang_info=lang), "FLAGGED_FOR_REVIEW")
                # Even if auto-moderation were enabled, unsupported languages must never auto-approve
                with patch.object(settings, "ENABLE_AUTO_MODERATION", True):
                    self.assertEqual(moderation_engine.determine_action(pred, lang_info=lang), "FLAGGED_FOR_REVIEW")

        # Multi-chunk text with hate speech near the end (beyond 512 chars) is caught
        long_hate = ("Sharing community learning notes today. " * 18) + "People of that religion are inferior and should be excluded from society."
        long_pred = inference_service.predict(long_hate)
        self.assertEqual(long_pred["label"], "Hate Speech")

        # Oversized normal text exceeding MAX_SINGLE_PASS_CHUNKS is marked Uncertain
        oversized = "Sharing positive community learning updates. " * 120
        oversized_pred = inference_service.predict(oversized)
        self.assertEqual(oversized_pred["label"], "Uncertain")
        self.assertTrue(oversized_pred["is_low_confidence"])
        self.assertEqual(moderation_engine.determine_action(oversized_pred), "FLAGGED_FOR_REVIEW")

    def test_unsupported_languages_consistent_across_sandbox_posts_and_comments(self):
        parent_post = {
            "id": "approved-parent-post",
            "author_id": self.user["id"],
            "author_username": self.user["username"],
            "content": "Open discussion thread",
            "content_type": "POST",
            "moderation_status": "APPROVED",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        db_manager._collections["posts"].append(parent_post)

        cases = [
            ("hi", "यह एक बहुत अच्छी किताब है।"),
            ("hi", "@user https://example.com 😀 यह एक बहुत अच्छी किताब है।"),
            ("mr", "मी आज घरी जात आहे."),
            ("hinglish", "Tum bahut stupid ho, mujhe tumse baat nahi karni."),
            ("mixed", "आज का दिन very bad था"),
            ("unsupported", "12345 !!! ???"),
            ("unsupported", "😀😀😀 https://example.com @user"),
            ("unsupported", "asdfgh qwerty zxcvb"),
        ]
        for expected_code, sample in cases:
            with self.subTest(lang=expected_code, sample=sample), patch.object(
                inference_service, "predict"
            ) as mock_predict:
                sandbox_resp = self.client.post(
                    "/api/v1/moderation/analyze",
                    json={"text": sample, "include_explanation": True},
                )
                self.assertEqual(sandbox_resp.status_code, 200, sandbox_resp.text)
                sandbox = sandbox_resp.json()
                self.assertFalse(sandbox["language_supported"])
                self.assertEqual(sandbox["action_recommendation"], "FLAGGED_FOR_REVIEW")
                self.assertEqual(sandbox["prediction"]["label"], "Uncertain")
                self.assertEqual(sandbox["prediction"]["confidence"], 0.0)
                self.assertEqual(sandbox["prediction"]["confidence_level"], "LOW")
                self.assertTrue(sandbox["prediction"]["is_low_confidence"])
                self.assertFalse(sandbox["prediction"]["confidence_available"])
                self.assertEqual(sandbox["prediction"]["prediction_source"], "unsupported_language")
                self.assertEqual(sandbox["prediction"]["probabilities"], {})
                self.assertIsNone(sandbox["prediction"]["raw_toxicity_scores"])

                post_resp = self.client.post(
                    "/api/v1/posts",
                    headers=self.headers,
                    json={"content": sample},
                )
                self.assertEqual(post_resp.status_code, 201, post_resp.text)
                post = post_resp.json()
                self.assertEqual(post["language"], expected_code)
                self.assertFalse(post["language_supported"])
                self.assertEqual(post["moderation_status"], "FLAGGED_FOR_REVIEW")
                self.assertEqual(post["ai_prediction"]["label"], "Uncertain")
                self.assertEqual(post["ai_prediction"]["confidence"], 0.0)
                self.assertFalse(post["ai_prediction"]["confidence_available"])
                self.assertEqual(post["ai_prediction"]["probabilities"], {})

                comment_resp = self.client.post(
                    "/api/v1/comments",
                    headers=self.headers,
                    json={"post_id": parent_post["id"], "content": sample},
                )
                self.assertEqual(comment_resp.status_code, 201, comment_resp.text)
                comment = comment_resp.json()
                self.assertEqual(comment["language"], expected_code)
                self.assertFalse(comment["language_supported"])
                self.assertEqual(comment["moderation_status"], "FLAGGED_FOR_REVIEW")
                self.assertEqual(comment["ai_prediction"]["label"], "Uncertain")
                self.assertEqual(comment["ai_prediction"]["confidence"], 0.0)
                self.assertFalse(comment["ai_prediction"]["confidence_available"])
                self.assertEqual(comment["ai_prediction"]["probabilities"], {})
                mock_predict.assert_not_called()

    def test_long_bilingual_article_and_ambiguous_english_word_routing(self):
        # Long article whose opening chunks are clean English but trailing chunk is Hinglish/Marathi
        long_bilingual = (
            "Community learning notes and civic updates in English. " * 12
            + "मी आज घरी जात आहे. Tum bahut stupid ho, mujhe tumse baat nahi karni."
        )
        with patch.object(inference_service, "predict") as mock_predict:
            article_resp = self.client.post(
                "/api/v1/posts/articles",
                headers=self.headers,
                data={"title": "Weekly Community Digest", "content": long_bilingual},
            )
        self.assertEqual(article_resp.status_code, 201, article_resp.text)
        article = article_resp.json()
        self.assertFalse(article["language_supported"])
        self.assertEqual(article["moderation_status"], "FLAGGED_FOR_REVIEW")
        self.assertEqual(article["ai_prediction"]["label"], "Uncertain")
        self.assertFalse(article["ai_prediction"]["confidence_available"])
        self.assertEqual(article["ai_prediction"]["prediction_source"], "unsupported_language")
        mock_predict.assert_not_called()

        # Ordinary English sentences with ambiguous words ("main", "ho", "kar") still run English RoBERTa
        for en_sample in (
            "The main issue is still unresolved.",
            "We saw a ho scale train and kar race.",
        ):
            with self.subTest(en_sample=en_sample):
                resp = self.client.post(
                    "/api/v1/moderation/analyze",
                    json={"text": en_sample, "include_explanation": True},
                )
                self.assertEqual(resp.status_code, 200, resp.text)
                body = resp.json()
                self.assertTrue(body["language_supported"])
                self.assertEqual(body["detected_language"], "English")
                self.assertTrue(body["prediction"]["confidence_available"])
                self.assertEqual(body["prediction"]["label"], "Normal")
                self.assertEqual(body["action_recommendation"], "FLAGGED_FOR_REVIEW")

    def test_api_endpoints_use_offline_model_and_keep_auto_publish_disabled(self):
        hate_text = "People of that religion are inferior and should be excluded from society."
        sandbox_resp = self.client.post(
            "/api/v1/moderation/analyze",
            json={"text": hate_text, "include_explanation": True},
        )
        self.assertEqual(sandbox_resp.status_code, 200, sandbox_resp.text)
        sandbox_body = sandbox_resp.json()
        self.assertEqual(sandbox_body["prediction"]["label"], "Hate Speech")
        self.assertTrue(sandbox_body["prediction"]["confidence_available"])
        self.assertFalse(sandbox_body["prediction"]["is_fallback"])
        self.assertFalse(sandbox_body["prediction"]["scores_calibrated"])
        self.assertEqual(sandbox_body["action_recommendation"], "FLAGGED_FOR_REVIEW")

        normal_resp = self.client.post(
            "/api/v1/posts",
            headers=self.headers,
            json={"content": "I visited a mosque with my Muslim and Jewish friends."},
        )
        self.assertEqual(normal_resp.status_code, 201, normal_resp.text)
        normal_body = normal_resp.json()
        self.assertEqual(normal_body["ai_prediction"]["label"], "Normal")
        self.assertTrue(normal_body["ai_prediction"]["confidence_available"])
        self.assertEqual(normal_body["moderation_status"], "FLAGGED_FOR_REVIEW")

        # Public feed stays empty because auto-publishing is disabled pending evaluation
        public_feed = self.client.get("/api/v1/posts")
        self.assertEqual(public_feed.status_code, 200)
        self.assertEqual(public_feed.json(), [])


class TestModerationAPIFallbackRouting(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._original_use_mongo = db_manager.use_mongo
        cls._original_db = db_manager.db
        cls._original_collections = {
            name: list(rows) for name, rows in db_manager._collections.items()
        }
        cls.client = TestClient(app)

    def setUp(self):
        self._orig_is_loaded = inference_service.is_loaded
        self._orig_pipeline = inference_service.pipeline
        self._orig_model_name = inference_service.model_name
        inference_service.is_loaded = False
        inference_service.pipeline = None
        inference_service.model_name = "heuristic-fallback"

        db_manager.use_mongo = False
        db_manager.db = None
        for rows in db_manager._collections.values():
            rows.clear()
        _request_history.clear()

        self.user = {
            "id": "mod-test-user",
            "username": "modtester",
            "email": "modtester@example.com",
            "password_hash": hash_password("password123"),
            "role": "USER",
            "terms_accepted": True,
            "is_active": True,
            "is_private": False,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        db_manager._collections["users"].append(self.user)
        token = create_access_token(data={"sub": self.user["id"], "role": self.user["role"]})
        self.headers = {"Authorization": f"Bearer {token}"}

    def tearDown(self):
        inference_service.is_loaded = self._orig_is_loaded
        inference_service.pipeline = self._orig_pipeline
        inference_service.model_name = self._orig_model_name
        for name, rows in self._original_collections.items():
            db_manager._collections[name] = list(rows)

    @classmethod
    def tearDownClass(cls):
        db_manager.use_mongo = cls._original_use_mongo
        db_manager.db = cls._original_db

    def test_sandbox_and_post_endpoints_route_fallback_predictions_to_review(self):
        sandbox_resp = self.client.post(
            "/api/v1/moderation/analyze",
            json={"text": "Muslims don't belong in this town.", "include_explanation": True},
        )
        self.assertEqual(sandbox_resp.status_code, 200, sandbox_resp.text)
        sandbox_body = sandbox_resp.json()
        self.assertEqual(sandbox_body["prediction"]["label"], "Hate Speech")
        self.assertTrue(sandbox_body["prediction"]["is_fallback"])
        self.assertEqual(sandbox_body["prediction"]["probabilities"], {})
        self.assertEqual(sandbox_body["action_recommendation"], "FLAGGED_FOR_REVIEW")

        post_resp = self.client.post(
            "/api/v1/posts",
            headers=self.headers,
            json={"content": "Muslims don't belong in this town."},
        )
        self.assertEqual(post_resp.status_code, 201, post_resp.text)
        post_body = post_resp.json()
        self.assertEqual(post_body["moderation_status"], "FLAGGED_FOR_REVIEW")
        self.assertEqual(post_body["ai_prediction"]["label"], "Hate Speech")
        self.assertTrue(post_body["ai_prediction"]["is_fallback"])

        benign_resp = self.client.post(
            "/api/v1/posts",
            headers=self.headers,
            json={"content": "I visited a mosque with my Muslim friends today."},
        )
        self.assertEqual(benign_resp.status_code, 201, benign_resp.text)
        benign_body = benign_resp.json()
        self.assertEqual(benign_body["moderation_status"], "FLAGGED_FOR_REVIEW")
        self.assertEqual(benign_body["ai_prediction"]["label"], "Uncertain")
        self.assertEqual(benign_body["ai_prediction"]["confidence"], 0.0)
        self.assertEqual(benign_body["ai_prediction"]["probabilities"], {})

        public_feed = self.client.get("/api/v1/posts")
        self.assertEqual(public_feed.status_code, 200)
        self.assertEqual(public_feed.json(), [])


if __name__ == "__main__":
    unittest.main()
