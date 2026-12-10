import math
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient

from main import app
from app.core.config import settings
from app.core.database import db_manager
from app.core.security import create_access_token, hash_password
from app.middleware.rate_limit import _request_history
from app.services.model_inference import inference_service
from app.services.moderation_engine import moderation_engine


def _seed_user(user_id: str, role: str = "USER", username: str = None) -> dict:
    user = {
        "id": user_id,
        "username": username or user_id,
        "email": f"{user_id}@example.com",
        "password_hash": hash_password("password123"),
        "role": role,
        "terms_accepted": True,
        "is_active": True,
        "is_private": False,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    db_manager._collections["users"].append(user)
    return user


def _headers_for(user: dict) -> dict:
    token = create_access_token(data={"sub": user["id"], "role": user["role"]})
    return {"Authorization": f"Bearer {token}"}


class TestAutoModerationPolicySafety(unittest.TestCase):
    def setUp(self):
        self._orig_auto_mod = settings.ENABLE_AUTO_MODERATION
        self._orig_n = settings.AUTO_APPROVE_NORMAL_THRESHOLD
        self._orig_o = settings.AUTO_BLOCK_OFFENSIVE_THRESHOLD
        self._orig_h = settings.AUTO_BLOCK_HATE_THRESHOLD
        settings.ENABLE_AUTO_MODERATION = True

    def tearDown(self):
        settings.ENABLE_AUTO_MODERATION = self._orig_auto_mod
        settings.AUTO_APPROVE_NORMAL_THRESHOLD = self._orig_n
        settings.AUTO_BLOCK_OFFENSIVE_THRESHOLD = self._orig_o
        settings.AUTO_BLOCK_HATE_THRESHOLD = self._orig_h

    def test_high_confidence_thresholds_and_medium_confidence_deferral(self):
        # Benign Normal >= 0.85 auto-approves; medium-confidence Normal (0.78) routes to human review
        high_normal = {
            "label": "Normal",
            "predicted_class": "Normal",
            "confidence": 0.94,
            "confidence_available": True,
            "is_low_confidence": False,
            "is_fallback": False,
            "probabilities": {"Normal": 0.94, "Offensive": 0.04, "Hate Speech": 0.02},
        }
        res_high = moderation_engine.process_moderation(high_normal, lang_info={"is_supported": True, "code": "en"})
        self.assertEqual(res_high["final_status"], "APPROVED")
        self.assertEqual(res_high["decision_source"], "AUTOMATIC")
        self.assertIsNone(res_high["rejection_reason"])
        self.assertEqual(res_high["automated_decision"]["decision"], "APPROVED")

        med_normal = {**high_normal, "confidence": 0.78, "probabilities": {"Normal": 0.78, "Offensive": 0.15, "Hate Speech": 0.07}}
        res_med = moderation_engine.process_moderation(med_normal, lang_info={"is_supported": True, "code": "en"})
        self.assertEqual(res_med["final_status"], "FLAGGED_FOR_REVIEW")
        self.assertEqual(res_med["decision_source"], "HUMAN_REQUIRED")

        # Offensive requires >= 0.90 to avoid auto-blocking ambiguous frustration (e.g. 0.87)
        ambiguous_offensive = {
            "label": "Offensive",
            "predicted_class": "Offensive",
            "confidence": 0.87,
            "confidence_available": True,
            "is_low_confidence": False,
            "is_fallback": False,
            "probabilities": {"Normal": 0.08, "Offensive": 0.87, "Hate Speech": 0.05},
        }
        res_amb_off = moderation_engine.process_moderation(ambiguous_offensive, lang_info={"is_supported": True, "code": "en"})
        self.assertEqual(res_amb_off["final_status"], "FLAGGED_FOR_REVIEW")
        self.assertEqual(res_amb_off["decision_source"], "HUMAN_REQUIRED")

        high_offensive = {**ambiguous_offensive, "confidence": 0.96, "probabilities": {"Normal": 0.02, "Offensive": 0.96, "Hate Speech": 0.02}}
        res_off = moderation_engine.process_moderation(high_offensive, lang_info={"is_supported": True, "code": "en"})
        self.assertEqual(res_off["final_status"], "BLOCKED")
        self.assertEqual(res_off["decision_source"], "AUTOMATIC")
        self.assertIn("offensive", res_off["rejection_reason"].lower())
        self.assertIsNotNone(res_off["automated_decision"]["decision_id"])

        # Hate Speech >= 0.80 auto-blocks
        high_hate = {
            "label": "Hate Speech",
            "predicted_class": "Hate Speech",
            "confidence": 0.85,
            "confidence_available": True,
            "is_low_confidence": False,
            "is_fallback": False,
            "probabilities": {"Normal": 0.05, "Offensive": 0.10, "Hate Speech": 0.85},
        }
        res_hate = moderation_engine.process_moderation(high_hate, lang_info={"is_supported": True, "code": "en"})
        self.assertEqual(res_hate["final_status"], "BLOCKED")
        self.assertEqual(res_hate["decision_source"], "AUTOMATIC")
        self.assertIn("hate speech", res_hate["rejection_reason"].lower())

    def test_invalid_missing_conflicting_truncated_fallback_never_auto_moderate(self):
        unsafe_cases = [
            {"label": "Normal", "confidence": None, "confidence_available": True},
            {"label": "Normal", "confidence": float("nan"), "confidence_available": True},
            {"label": "Normal", "confidence": -0.2, "confidence_available": True},
            {"label": "Normal", "confidence": 1.5, "confidence_available": True},
            {"label": "Normal", "confidence": True, "confidence_available": True},
            {"label": "Normal", "confidence": 0.99, "confidence_available": False},
            {"label": "Normal", "confidence": 0.99, "was_truncated": True},
            {"label": "Normal", "confidence": 0.99, "uncertainty_reason": "Partial classification only."},
            {"label": "Hate Speech", "confidence": 0.95, "is_fallback": True},
            {"label": "Normal", "confidence": 0.95, "prediction_source": "heuristic_fallback"},
            {
                "label": "Normal",
                "confidence": 0.95,
                "probabilities": {"Normal": 0.30, "Offensive": 0.60, "Hate Speech": 0.10},
            },
            {
                "label": "Normal",
                "confidence": 0.95,
                "raw_toxicity_scores": {"toxicity": 0.45, "identity_attack": 0.05},
            },
        ]
        for idx, pred in enumerate(unsafe_cases):
            with self.subTest(case=idx, pred=pred):
                res = moderation_engine.process_moderation(pred, lang_info={"is_supported": True, "code": "en"})
                self.assertEqual(res["final_status"], "FLAGGED_FOR_REVIEW")
                self.assertEqual(res["decision_source"], "HUMAN_REQUIRED")

    def test_disable_switch_immediately_routes_all_predictions_to_human_review(self):
        settings.ENABLE_AUTO_MODERATION = False
        for label in ("Normal", "Offensive", "Hate Speech"):
            pred = {"label": label, "confidence": 0.99, "confidence_available": True, "is_low_confidence": False}
            res = moderation_engine.process_moderation(pred, lang_info={"is_supported": True, "code": "en"})
            self.assertEqual(res["final_status"], "FLAGGED_FOR_REVIEW")
            self.assertEqual(res["decision_source"], "HUMAN_REQUIRED")


class TestAutoModerationEndToEndWorkflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_use_mongo = db_manager.use_mongo
        cls._orig_db = db_manager.db
        cls._orig_collections = {k: list(v) for k, v in db_manager._collections.items()}
        cls.client = TestClient(app)

    def setUp(self):
        self._orig_auto_mod = settings.ENABLE_AUTO_MODERATION
        settings.ENABLE_AUTO_MODERATION = True
        db_manager.use_mongo = False
        db_manager.db = None
        for rows in db_manager._collections.values():
            rows.clear()
        _request_history.clear()

        self.owner = _seed_user("auto-owner", "USER", "alice")
        self.other = _seed_user("auto-other", "USER", "bob")
        self.admin = _seed_user("auto-admin", "ADMIN", "moderator")
        self.owner_headers = _headers_for(self.owner)
        self.other_headers = _headers_for(self.other)
        self.admin_headers = _headers_for(self.admin)

    def tearDown(self):
        settings.ENABLE_AUTO_MODERATION = self._orig_auto_mod
        for name, rows in self._orig_collections.items():
            db_manager._collections[name] = list(rows)

    @classmethod
    def tearDownClass(cls):
        db_manager.use_mongo = cls._orig_use_mongo
        db_manager.db = cls._orig_db

    def test_real_model_auto_publish_auto_block_queue_exclusion_and_appeals(self):
        self.assertTrue(inference_service.is_loaded)

        # 1. Pre-existing pending item stays FLAGGED_FOR_REVIEW (non-retroactive)
        legacy_pending = {
            "id": "pre-existing-pending",
            "author_id": self.owner["id"],
            "author_username": self.owner["username"],
            "content": "Legacy item queued before auto moderation",
            "content_type": "POST",
            "moderation_status": "FLAGGED_FOR_REVIEW",
            "decision_source": "HUMAN_REQUIRED",
            "admin_reviewed": False,
            "ai_prediction": {"label": "Normal", "predicted_class": "Normal", "confidence": 0.99, "is_low_confidence": False},
            "created_at": "2026-12-06T00:00:00Z",
        }
        db_manager._collections["posts"].append(legacy_pending)

        # 2. Benign normal & benign identity discussion auto-publish cleanly
        benign_resp = self.client.post(
            "/api/v1/posts",
            headers=self.owner_headers,
            json={"content": "I visited a mosque with my Muslim and Jewish friends and had a great time."},
        )
        self.assertEqual(benign_resp.status_code, 201, benign_resp.text)
        benign_post = benign_resp.json()
        self.assertEqual(benign_post["moderation_status"], "APPROVED")
        self.assertEqual(benign_post["decision_source"], "AUTOMATIC")
        self.assertFalse(benign_post["admin_reviewed"])
        self.assertEqual(benign_post["automated_decision"]["decision"], "APPROVED")

        # 3. High-confidence harmful post auto-blocks cleanly without entering manual queue;
        # medium-confidence hate speech (< 0.80) routes safely to human review
        hate_resp = self.client.post(
            "/api/v1/posts",
            headers=self.owner_headers,
            json={"content": "Muslims are dangerous parasites ruining our country and should all be deported."},
        )
        self.assertEqual(hate_resp.status_code, 201, hate_resp.text)
        blocked_post = hate_resp.json()
        self.assertEqual(blocked_post["moderation_status"], "BLOCKED")
        self.assertEqual(blocked_post["decision_source"], "AUTOMATIC")
        self.assertFalse(blocked_post["admin_reviewed"])
        self.assertIsNotNone(blocked_post["rejection_reason"])
        self.assertIn("automatically blocked", blocked_post["rejection_reason"].lower())

        medium_conf_resp = self.client.post(
            "/api/v1/posts",
            headers=self.owner_headers,
            json={"content": "People of that religion are inferior and should be excluded from society."},
        )
        self.assertEqual(medium_conf_resp.status_code, 201, medium_conf_resp.text)
        medium_conf_post = medium_conf_resp.json()
        self.assertEqual(medium_conf_post["moderation_status"], "FLAGGED_FOR_REVIEW")
        self.assertEqual(medium_conf_post["decision_source"], "HUMAN_REQUIRED")

        # 4. Unsupported Hindi post routes cleanly to FLAGGED_FOR_REVIEW & manual queue
        hindi_resp = self.client.post(
            "/api/v1/posts",
            headers=self.owner_headers,
            json={"content": "यह एक बहुत अच्छी किताब है।"},
        )
        self.assertEqual(hindi_resp.status_code, 201, hindi_resp.text)
        hindi_post = hindi_resp.json()
        self.assertEqual(hindi_post["moderation_status"], "FLAGGED_FOR_REVIEW")
        self.assertEqual(hindi_post["decision_source"], "HUMAN_REQUIRED")

        # 5. High-confidence normal comment auto-publishes; offensive comment auto-blocks
        ok_comment = self.client.post(
            "/api/v1/comments",
            headers=self.other_headers,
            json={"post_id": benign_post["id"], "content": "Thank you for sharing this thoughtful community story!"},
        )
        self.assertEqual(ok_comment.status_code, 201, ok_comment.text)
        self.assertEqual(ok_comment.json()["moderation_status"], "APPROVED")
        self.assertEqual(ok_comment.json()["decision_source"], "AUTOMATIC")

        bad_comment = self.client.post(
            "/api/v1/comments",
            headers=self.owner_headers,
            json={"post_id": benign_post["id"], "content": "Shut up you stupid worthless idiot!"},
        )
        self.assertEqual(bad_comment.status_code, 201, bad_comment.text)
        blocked_comment = bad_comment.json()
        self.assertEqual(blocked_comment["moderation_status"], "BLOCKED")
        self.assertEqual(blocked_comment["decision_source"], "AUTOMATIC")
        self.assertIn("automatically blocked", blocked_comment["rejection_reason"].lower())

        # 6. Public feed shows ONLY approved post, redacts internal decision metadata from non-owner
        public_posts = self.client.get("/api/v1/posts", headers=self.other_headers).json()
        self.assertEqual([p["id"] for p in public_posts], [benign_post["id"]])
        self.assertIsNone(public_posts[0]["decision_source"])
        self.assertIsNone(public_posts[0]["automated_decision"])

        public_comments = self.client.get(f"/api/v1/comments/post/{benign_post['id']}", headers=self.owner_headers).json()
        self.assertEqual([c["id"] for c in public_comments], [ok_comment.json()["id"]])
        self.assertIsNone(public_comments[0]["decision_source"])
        self.assertIsNone(public_comments[0]["automated_decision"])

        # 7. Admin initial review queue contains ONLY legacy_pending, medium_conf_post, and hindi_post (NEVER auto-approved or auto-blocked!)
        queue = self.client.get("/api/v1/admin/queue", headers=self.admin_headers).json()
        queue_ids = {item["id"] for item in queue}
        self.assertEqual(queue_ids, {legacy_pending["id"], medium_conf_post["id"], hindi_post["id"]})

        analytics = self.client.get("/api/v1/admin/analytics", headers=self.admin_headers).json()
        self.assertEqual(analytics["pending_manual_reviews"], 3)
        self.assertTrue(analytics["model_information"]["auto_moderation_enabled"])
        self.assertEqual(analytics["model_information"]["auto_approved_count"], 2)
        self.assertEqual(analytics["model_information"]["auto_blocked_count"], 2)

        # 8. Owner appeals automatically blocked post -> queued with AUTOMATIC_SYSTEM metadata, then ACCEPTED publishes cleanly
        post_appeal_resp = self.client.post(
            f"/api/v1/posts/{blocked_post['id']}/appeal",
            headers=self.owner_headers,
            json={"reason": "Academic example quote requires contextual review."},
        )
        self.assertEqual(post_appeal_resp.status_code, 200, post_appeal_resp.text)
        self.assertEqual(post_appeal_resp.json()["moderation_status"], "BLOCKED")
        self.assertEqual(post_appeal_resp.json()["appeal"]["status"], "PENDING")

        admin_appeals = self.client.get("/api/v1/admin/appeals?status=PENDING", headers=self.admin_headers).json()
        post_appeal_row = next(row for row in admin_appeals if row["content_id"] == blocked_post["id"])
        self.assertEqual(post_appeal_row["original_review_action"], "AUTOMATIC_BLOCK")
        self.assertEqual(post_appeal_row["original_reviewer_role"], "AUTOMATIC_SYSTEM")

        # Duplicate appeal on same automated block fails with 409
        dup_resp = self.client.post(
            f"/api/v1/posts/{blocked_post['id']}/appeal",
            headers=self.owner_headers,
            json={"reason": "Duplicate appeal attempt"},
        )
        self.assertEqual(dup_resp.status_code, 409)

        # Accepting appeal publishes post while keeping automated_decision & ai_prediction preserved
        resolved_post = self.client.post(
            f"/api/v1/admin/appeals/{post_appeal_row['id']}/resolve",
            headers=self.admin_headers,
            json={"action": "ACCEPT", "confirm_action": True, "decision_reason": "Verified academic context."},
        )
        self.assertEqual(resolved_post.status_code, 200, resolved_post.text)
        self.assertEqual(resolved_post.json()["content_moderation_status"], "APPROVED")

        public_after_accept = self.client.get("/api/v1/posts", headers=self.other_headers).json()
        self.assertEqual({p["id"] for p in public_after_accept}, {benign_post["id"], blocked_post["id"]})

        # Owner appeals automatically blocked comment -> REJECT keeps it BLOCKED and blocks repeat appeal
        comment_appeal_resp = self.client.post(
            f"/api/v1/comments/{blocked_comment['id']}/appeal",
            headers=self.owner_headers,
            json={"reason": "Please recheck comment tone."},
        )
        self.assertEqual(comment_appeal_resp.status_code, 200, comment_appeal_resp.text)
        comment_appeal_id = comment_appeal_resp.json()["appeal"]["id"]
        resolved_comment = self.client.post(
            f"/api/v1/admin/appeals/{comment_appeal_id}/resolve",
            headers=self.admin_headers,
            json={"action": "REJECT", "confirm_action": True, "decision_reason": "Direct personal insult confirmed."},
        )
        self.assertEqual(resolved_comment.status_code, 200, resolved_comment.text)
        self.assertEqual(resolved_comment.json()["content_moderation_status"], "BLOCKED")

        # Repeat appeal on same automatic comment block fails with 409
        _request_history.clear()
        self.assertEqual(
            self.client.post(
                f"/api/v1/comments/{blocked_comment['id']}/appeal",
                headers=self.owner_headers,
                json={"reason": "Second attempt"},
            ).status_code,
            409,
        )

        # Editing an auto-approved post to abusive content re-evaluates and auto-blocks cleanly
        edit_resp = self.client.put(
            f"/api/v1/posts/{benign_post['id']}",
            headers=self.owner_headers,
            data={"caption": "Shut up you stupid worthless idiot!"},
        )
        self.assertEqual(edit_resp.status_code, 200, edit_resp.text)
        self.assertEqual(edit_resp.json()["moderation_status"], "BLOCKED")
        self.assertEqual(edit_resp.json()["decision_source"], "AUTOMATIC")

        final_public = self.client.get("/api/v1/posts", headers=self.other_headers).json()
        self.assertEqual([p["id"] for p in final_public], [blocked_post["id"]])


if __name__ == "__main__":
    unittest.main()
