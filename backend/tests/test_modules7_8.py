import unittest
from datetime import datetime, timezone
from fastapi.testclient import TestClient

from main import app
from app.core.security import create_access_token, hash_password
from app.core.database import db_manager
from app.middleware.rate_limit import _request_history

client = TestClient(app)


def _seed_user(user_id: str, role: str = "USER", username: str = "testuser"):
    doc = {
        "id": user_id,
        "username": username,
        "email": f"{user_id}@example.com",
        "password_hash": hash_password("password123"),
        "role": role,
        "is_active": True,
        "terms_accepted": True,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    db_manager._collections["users"].append(doc)
    return doc


def _seed_post(author_id: str, author_username: str, status: str = "APPROVED", label: str = "Normal"):
    post = {
        "id": f"post-{len(db_manager._collections['posts']) + 1}",
        "author_id": author_id,
        "author_username": author_username,
        "content": "Sample moderated content for testing.",
        "language": "en",
        "moderation_recommendation": "Publish",
        "moderation_status": status,
        "moderation_explanation": "Test explanation",
        "ai_prediction": {
            "label": label,
            "predicted_class": label,
            "confidence": 0.91,
            "confidence_level": "HIGH",
            "probabilities": {"Hate Speech": 0.02, "Offensive": 0.07, "Normal": 0.91},
            "is_low_confidence": False,
            "model_name": "xlm-roberta-base",
            "model_version": "1.0.0",
            "inference_timestamp": datetime.now(timezone.utc).isoformat(),
            "explanation": {"method": "LIME", "top_words": []},
        },
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    db_manager._collections["posts"].append(post)
    db_manager._collections["moderation_logs"].append({
        "post_id": post["id"],
        "ai_label": label,
        "confidence": 0.91,
        "recommendation": "Publish",
        "action_taken": status,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })
    return post


def _seed_comment(author_id: str, author_username: str, status: str = "APPROVED", label: str = "Normal"):
    comment = {
        "id": f"comment-{len(db_manager._collections['comments']) + 1}",
        "post_id": "source-post-id",
        "author_id": author_id,
        "author_username": author_username,
        "content": "A moderated comment for testing.",
        "language": "en",
        "moderation_recommendation": "Manual Review" if status == "FLAGGED_FOR_REVIEW" else "Publish",
        "moderation_status": status,
        "moderation_explanation": "Test explanation",
        "ai_prediction": {
            "label": label,
            "predicted_class": label,
            "confidence": 0.61,
            "confidence_level": "MEDIUM",
            "probabilities": {"Hate Speech": 0.61, "Offensive": 0.19, "Normal": 0.2},
            "is_low_confidence": False,
            "model_name": "heuristic-fallback",
            "model_version": "1.0.0",
            "inference_timestamp": datetime.now(timezone.utc).isoformat(),
            "explanation": {"method": "LIME", "top_words": []},
        },
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    db_manager._collections["comments"].append(comment)
    db_manager._collections["moderation_logs"].append({
        "content_id": comment["id"],
        "content_type": "comment",
        "ai_label": label,
        "confidence": 0.61,
        "recommendation": comment["moderation_recommendation"],
        "action_taken": status,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })
    return comment


class TestModules7And8DashboardAdmin(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._orig_posts = list(db_manager._collections.get("posts", []))
        cls._orig_comments = list(db_manager._collections.get("comments", []))
        cls._orig_users = list(db_manager._collections.get("users", []))
        cls._orig_logs = list(db_manager._collections.get("moderation_logs", []))
        cls._orig_audit_logs = list(db_manager._collections.get("audit_logs", []))
        cls._orig_consents = list(db_manager._collections.get("consent_records", []))
        cls._orig_privacy_requests = list(db_manager._collections.get("privacy_requests", []))
        cls._orig_appeals = list(db_manager._collections.get("appeals", []))
        cls._orig_notifications = list(db_manager._collections.get("notifications", []))

    def setUp(self):
        client.cookies.clear()
        db_manager._collections["posts"] = []
        db_manager._collections["moderation_logs"] = []
        db_manager._collections["comments"] = []
        db_manager._collections["appeals"] = []
        db_manager._collections["notifications"] = []
        db_manager._collections["users"] = list(self._orig_users)
        db_manager._collections["audit_logs"] = []
        db_manager._collections["consent_records"] = []
        db_manager._collections["privacy_requests"] = []
        _request_history.clear()

    def tearDown(self):
        db_manager._collections["posts"] = list(self._orig_posts)
        db_manager._collections["comments"] = list(self._orig_comments)
        db_manager._collections["users"] = list(self._orig_users)
        db_manager._collections["moderation_logs"] = list(self._orig_logs)
        db_manager._collections["audit_logs"] = list(self._orig_audit_logs)
        db_manager._collections["consent_records"] = list(self._orig_consents)
        db_manager._collections["privacy_requests"] = list(self._orig_privacy_requests)
        db_manager._collections["appeals"] = list(self._orig_appeals)
        db_manager._collections["notifications"] = list(self._orig_notifications)

    def test_unauthorized_user_blocked_from_admin_queue(self):
        user = _seed_user("regular-user-id", "USER")
        user_token = create_access_token(data={"sub": user["id"], "role": "USER"})
        response = client.get(
            "/api/v1/admin/queue",
            headers={"Authorization": f"Bearer {user_token}"},
        )
        self.assertEqual(response.status_code, 403)

    def test_unauthenticated_admin_routes_rejected(self):
        for path in ["/api/v1/admin/analytics", "/api/v1/admin/report", "/api/v1/admin/users", "/api/v1/admin/privacy-requests"]:
            response = client.get(path)
            self.assertEqual(response.status_code, 401, msg=path)

    def test_admin_authorized_access_to_analytics(self):
        admin = _seed_user("admin-id", "ADMIN", "admin")
        admin_token = create_access_token(data={"sub": admin["id"], "role": "ADMIN"})
        _seed_post(admin["id"], "admin", status="FLAGGED_FOR_REVIEW", label="Offensive")

        response = client.get(
            "/api/v1/admin/analytics",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["total_posts"], 1)
        self.assertEqual(data["flagged_count"], 1)
        self.assertIn("confidence_distribution", data)
        self.assertIn("model_evaluation", data)

    def test_admin_report_generation_from_real_data(self):
        admin = _seed_user("admin-id-2", "ADMIN", "admin2")
        admin_token = create_access_token(data={"sub": admin["id"], "role": "ADMIN"})
        _seed_post(admin["id"], "admin2")

        response = client.get(
            "/api/v1/admin/report",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        self.assertEqual(response.status_code, 200)
        report = response.json()
        self.assertEqual(report["system_summary"]["total_posts"], 1)

    def test_empty_analytics_zero_posts(self):
        admin = _seed_user("admin-empty", "ADMIN", "adminempty")
        admin_token = create_access_token(data={"sub": admin["id"], "role": "ADMIN"})
        response = client.get(
            "/api/v1/admin/analytics",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total_posts"], 0)
        self.assertEqual(response.json()["total_moderation_items"], 0)
        self.assertEqual(response.json()["pending_manual_reviews"], 0)
        self.assertEqual(response.json()["model_evaluation"]["evaluation_status"], "NOT_AVAILABLE")

    def test_user_data_isolation_dashboard_me(self):
        user_a = _seed_user("user-a", "USER", "alice")
        user_b = _seed_user("user-b", "USER", "bob")
        _seed_post(user_a["id"], "alice")
        _seed_post(user_b["id"], "bob")

        token_a = create_access_token(data={"sub": user_a["id"], "role": "USER"})
        response = client.get(
            "/api/v1/dashboard/me",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["stats"]["total_posts"], 1)
        self.assertEqual(len(body["posts"]), 1)
        self.assertEqual(body["posts"][0]["author_id"], user_a["id"])

    def test_user_cannot_access_admin_users(self):
        user = _seed_user("user-block", "USER")
        token = create_access_token(data={"sub": user["id"], "role": "USER"})
        response = client.get(
            "/api/v1/admin/users",
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(response.status_code, 403)

    def test_user_is_rejected_from_every_admin_api_family(self):
        user = _seed_user("admin-api-block", "USER")
        token = create_access_token(data={"sub": user["id"], "role": "ADMIN"})
        headers = {"Authorization": f"Bearer {token}"}
        paths = [
            ("GET", "/api/v1/admin/queue"),
            ("GET", "/api/v1/admin/content/missing"),
            ("POST", "/api/v1/admin/review/missing"),
            ("GET", "/api/v1/admin/analytics"),
            ("GET", "/api/v1/admin/report"),
            ("GET", "/api/v1/admin/moderation-history"),
            ("GET", "/api/v1/admin/audit-logs"),
            ("GET", "/api/v1/admin/users"),
            ("GET", "/api/v1/admin/privacy-requests"),
            ("PATCH", "/api/v1/admin/privacy-requests/missing"),
        ]
        for method, path in paths:
            payload = {"action": "APPROVED"} if method == "POST" else {"status": "RESOLVED", "response": "Handled"} if method == "PATCH" else None
            response = client.request(method, path, headers=headers, json=payload)
            self.assertEqual(response.status_code, 403, msg=path)

    def test_user_dashboard_includes_only_own_posts_comments_and_history(self):
        user_a = _seed_user("dashboard-owner", "USER", "owner")
        user_b = _seed_user("dashboard-other", "USER", "other")
        _seed_post(user_a["id"], "owner")
        own_comment = _seed_comment(user_a["id"], "owner", "FLAGGED_FOR_REVIEW", "Hate Speech")
        _seed_comment(user_b["id"], "other")
        token = create_access_token(data={"sub": user_a["id"], "role": "USER"})

        response = client.get("/api/v1/dashboard/me", headers={"Authorization": f"Bearer {token}"})

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["stats"]["total_posts"], 1)
        self.assertEqual(body["stats"]["total_comments"], 1)
        self.assertEqual([item["author_id"] for item in body["comments"]], [user_a["id"]])
        self.assertEqual(body["pending_items"][0]["type"], "comment")
        own_history = next(entry for entry in body["moderation_history"] if entry["content_id"] == own_comment["id"])
        self.assertEqual(own_history["content_type"], "comment")
        self.assertNotIn(user_b["id"], str(body))

    def test_admin_queue_includes_comments_without_author_details(self):
        admin = _seed_user("admin-comment-queue", "ADMIN", "moderator")
        _seed_comment("private-author-id", "private-author", "FLAGGED_FOR_REVIEW", "Offensive")
        token = create_access_token(data={"sub": admin["id"], "role": "ADMIN"})

        response = client.get("/api/v1/admin/queue", headers={"Authorization": f"Bearer {token}"})

        self.assertEqual(response.status_code, 200)
        queued = response.json()[0]
        self.assertEqual(queued["content_type"], "comment")
        self.assertNotIn("author_id", queued)
        self.assertNotIn("author_username", queued)
        self.assertNotIn("private-author", str(queued))

    def test_admin_can_review_comment_and_action_is_audited_without_notes_or_ip(self):
        admin = _seed_user("admin-comment-review", "ADMIN", "moderator")
        comment = _seed_comment("private-author", "private-author", "FLAGGED_FOR_REVIEW", "Offensive")
        token = create_access_token(data={"sub": admin["id"], "role": "ADMIN"})

        response = client.post(
            f"/api/v1/admin/review/{comment['id']}?content_type=comment",
            headers={"Authorization": f"Bearer {token}"},
            json={"action": "APPROVED", "confirm_action": True, "review_notes": "Reviewed"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["moderation_status"], "APPROVED")
        self.assertEqual(db_manager._collections["comments"][0]["moderation_status"], "APPROVED")
        log = db_manager._collections["audit_logs"][-1]
        self.assertEqual(log["event_type"], "ADMIN_REVIEW_COMMENT")
        self.assertNotIn("ip_address", log)
        self.assertNotIn("Reviewed", log["details"])

    def test_admin_decision_requires_explicit_confirmation(self):
        admin = _seed_user("admin-confirmation", "ADMIN", "moderator")
        comment = _seed_comment("author", "author", "FLAGGED_FOR_REVIEW", "Offensive")
        token = create_access_token(data={"sub": admin["id"], "role": "ADMIN"})
        response = client.post(
            f"/api/v1/admin/review/{comment['id']}?content_type=comment",
            headers={"Authorization": f"Bearer {token}"},
            json={"action": "REJECT"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(comment["moderation_status"], "FLAGGED_FOR_REVIEW")

    def test_admin_analytics_aggregates_actual_posts_and_comments(self):
        admin = _seed_user("admin-analytics", "ADMIN", "moderator")
        _seed_post("user-a", "user-a", "APPROVED", "Normal")
        _seed_comment("user-b", "user-b", "FLAGGED_FOR_REVIEW", "Hate Speech")
        token = create_access_token(data={"sub": admin["id"], "role": "ADMIN"})

        response = client.get("/api/v1/admin/analytics", headers={"Authorization": f"Bearer {token}"})

        data = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(data["total_moderation_items"], 2)
        self.assertEqual(data["approved_count"], 1)
        self.assertEqual(data["flagged_count"], 1)
        self.assertEqual(data["pending_manual_reviews"], 1)
        self.assertEqual(data["hate_speech_count"], 1)
        self.assertEqual(sum(bucket["count"] for bucket in data["confidence_distribution"]), 2)

    def test_mark_reviewed_clears_pending_count_without_rewriting_final_status(self):
        admin = _seed_user("admin-mark-reviewed", "ADMIN", "moderator")
        post = _seed_post("post-author", "post-author", "FLAGGED_FOR_REVIEW", "Offensive")
        token = create_access_token(data={"sub": admin["id"], "role": "ADMIN"})
        headers = {"Authorization": f"Bearer {token}"}

        action = client.post(
            f"/api/v1/admin/review/{post['id']}",
            headers=headers,
            json={"action": "MARK_REVIEWED"},
        )
        analytics = client.get("/api/v1/admin/analytics", headers=headers).json()
        queue = client.get("/api/v1/admin/queue", headers=headers).json()

        self.assertEqual(action.status_code, 200)
        self.assertEqual(action.json()["moderation_status"], "FLAGGED_FOR_REVIEW")
        self.assertEqual(analytics["flagged_count"], 1)
        self.assertEqual(analytics["pending_manual_reviews"], 0)
        self.assertEqual(queue, [])

    def test_login_uses_http_only_session_cookie_and_logout_clears_it(self):
        user = _seed_user("cookie-user", "USER", "cookieuser")
        response = client.post("/api/v1/auth/login", json={"email": user["email"], "password": "password123"})

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("access_token", response.json())
        cookie_header = response.headers["set-cookie"].lower()
        self.assertIn("httponly", cookie_header)
        self.assertIn("samesite=strict", cookie_header)
        self.assertEqual(client.get("/api/v1/dashboard/me").status_code, 200)
        logout = client.post("/api/v1/auth/logout")
        self.assertEqual(logout.status_code, 204)
        self.assertEqual(client.get("/api/v1/dashboard/me").status_code, 401)

    def test_inactive_account_session_is_rejected(self):
        user = _seed_user("inactive-user", "USER", "inactive")
        user["is_active"] = False
        token = create_access_token(data={"sub": user["id"], "role": "USER"})
        response = client.get("/api/v1/dashboard/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(response.status_code, 401)

    def test_cookie_session_rejects_untrusted_origin_for_mutations(self):
        user = _seed_user("csrf-user", "USER", "csrf")
        token = create_access_token(data={"sub": user["id"], "role": "USER"})
        client.cookies.set("moderation_session", token, path="/api/v1")
        response = client.post(
            "/api/v1/privacy/delete-account",
            headers={"Origin": "https://attacker.example"},
        )
        self.assertEqual(response.status_code, 403)

    def test_admin_review_updates_post_and_log(self):
        admin = _seed_user("admin-review", "ADMIN", "reviewadmin")
        post = _seed_post("other-user", "other", status="FLAGGED_FOR_REVIEW", label="Hate Speech")
        admin_token = create_access_token(data={"sub": admin["id"], "role": "ADMIN"})

        response = client.post(
            f"/api/v1/admin/review/{post['id']}",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"action": "APPROVED", "confirm_action": True, "review_notes": "False positive"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["moderation_status"], "APPROVED")

        log = next(l for l in db_manager._collections["moderation_logs"] if l["post_id"] == post["id"])
        self.assertIsNotNone(log.get("human_review"))
        self.assertEqual(log["human_review"]["review_action"], "OVERRIDDEN_APPROVE")

    def test_appeal_only_own_post(self):
        owner = _seed_user("owner-id", "USER", "owner")
        other = _seed_user("other-id", "USER", "other")
        post = _seed_post(owner["id"], "owner", status="BLOCKED")
        other_token = create_access_token(data={"sub": other["id"], "role": "USER"})

        response = client.post(
            f"/api/v1/posts/{post['id']}/appeal",
            headers={"Authorization": f"Bearer {other_token}"},
            json={"reason": "This was a mistake"},
        )
        self.assertEqual(response.status_code, 403)

    def test_new_appeal_keeps_blocked_status_and_queues_appeal_for_review(self):
        owner = _seed_user("appeal-owner", "USER", "owner")
        admin = _seed_user("appeal-admin", "ADMIN", "appealadmin")
        post = _seed_post(owner["id"], "owner", status="BLOCKED")
        post["admin_reviewed"] = True
        token = create_access_token(data={"sub": owner["id"], "role": "USER"})
        admin_token = create_access_token(data={"sub": admin["id"], "role": "ADMIN"})
        response = client.post(
            f"/api/v1/posts/{post['id']}/appeal",
            headers={"Authorization": f"Bearer {token}"},
            json={"reason": "Please review this carefully"},
        )
        dashboard = client.get("/api/v1/dashboard/me", headers={"Authorization": f"Bearer {token}"}).json()
        appeals_queue = client.get("/api/v1/admin/appeals?status=PENDING", headers={"Authorization": f"Bearer {admin_token}"}).json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["moderation_status"], "BLOCKED")
        self.assertEqual(response.json()["appeal_status"], "PENDING")
        self.assertEqual(dashboard["stats"]["blocked_posts"], 1)
        self.assertEqual(len(appeals_queue), 1)
        self.assertEqual(appeals_queue[0]["content_id"], post["id"])
        self.assertEqual(appeals_queue[0]["appeal_reason"], "Please review this carefully")

    def test_public_post_feed_never_exposes_unapproved_statuses(self):
        _seed_user("feed-author", "USER", "author")
        _seed_post("feed-author", "author", status="BLOCKED", label="Hate Speech")
        approved = _seed_post("feed-author", "author", status="APPROVED", label="Normal")
        self.assertEqual(client.get("/api/v1/posts?status_filter=BLOCKED").status_code, 400)
        response = client.get("/api/v1/posts")
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["id"] for item in response.json()], [approved["id"]])

    def test_privacy_requests_are_account_scoped_and_admin_handled(self):
        owner = _seed_user("privacy-owner", "USER", "owner")
        other = _seed_user("privacy-other", "USER", "other")
        admin = _seed_user("privacy-admin", "ADMIN", "privacyadmin")
        owner_token = create_access_token(data={"sub": owner["id"], "role": "USER"})
        other_token = create_access_token(data={"sub": other["id"], "role": "USER"})
        admin_token = create_access_token(data={"sub": admin["id"], "role": "ADMIN"})

        submitted = client.post(
            "/api/v1/privacy/requests",
            headers={"Authorization": f"Bearer {owner_token}"},
            json={"request_type": "PRIVACY_CONCERN", "description": "Please explain this record."},
        )
        self.assertEqual(submitted.status_code, 201)
        request_id = submitted.json()["id"]
        self.assertEqual(client.get("/api/v1/privacy/requests/me", headers={"Authorization": f"Bearer {other_token}"}).json(), [])
        unauthorized = client.get("/api/v1/admin/privacy-requests", headers={"Authorization": f"Bearer {other_token}"})
        self.assertEqual(unauthorized.status_code, 403)

        queue = client.get("/api/v1/admin/privacy-requests", headers={"Authorization": f"Bearer {admin_token}"})
        self.assertEqual(queue.status_code, 200)
        self.assertEqual(queue.json()[0]["requester_reference"], owner["id"])
        self.assertNotIn("email", queue.json()[0])
        updated = client.patch(
            f"/api/v1/admin/privacy-requests/{request_id}",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"status": "RESOLVED", "response": "Your request was reviewed."},
        )
        self.assertEqual(updated.status_code, 200)
        mine = client.get("/api/v1/privacy/requests/me", headers={"Authorization": f"Bearer {owner_token}"})
        self.assertEqual(mine.json()[0]["response"], "Your request was reviewed.")

    def test_profile_correction_requires_current_password_and_updates_actual_account(self):
        owner = _seed_user("profile-owner", "USER", "profileuser")
        token = create_access_token(data={"sub": owner["id"], "role": "USER"})
        response = client.patch(
            "/api/v1/auth/profile",
            headers={"Authorization": f"Bearer {token}"},
            json={"username": "corrected-user", "current_password": "password123"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(owner["username"], "corrected-user")
        rejected = client.patch(
            "/api/v1/auth/profile",
            headers={"Authorization": f"Bearer {token}"},
            json={"email": "new@example.com", "current_password": "wrong-pass"},
        )
        self.assertEqual(rejected.status_code, 403)

    def test_data_export_contains_only_current_users_records(self):
        owner = _seed_user("export-owner", "USER", "owner")
        other = _seed_user("export-other", "USER", "other")
        own_post = _seed_post(owner["id"], "owner")
        _seed_post(other["id"], "other")
        own_comment = _seed_comment(owner["id"], "owner")
        _seed_comment(other["id"], "other")
        db_manager._collections["consent_records"].append({"id": "owner-consent", "user_id": owner["id"], "consent_type": "analytics_cookies"})
        db_manager._collections["consent_records"].append({"id": "other-consent", "user_id": other["id"], "consent_type": "analytics_cookies"})
        token = create_access_token(data={"sub": owner["id"], "role": "USER"})
        response = client.get("/api/v1/privacy/export-data", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual([row["id"] for row in body["posts"]], [own_post["id"]])
        self.assertEqual([row["id"] for row in body["comments"]], [own_comment["id"]])
        self.assertEqual([row["id"] for row in body["consent_preferences"]], ["owner-consent"])
        self.assertNotIn("password_hash", str(body))

    def test_account_deletion_requires_confirmation_and_removes_owned_records(self):
        owner = _seed_user("delete-owner", "USER", "deleteuser")
        own_post = _seed_post(owner["id"], "deleteuser")
        own_comment = _seed_comment(owner["id"], "deleteuser")
        db_manager._collections["consent_records"].append({"id": "delete-consent", "user_id": owner["id"]})
        db_manager._collections["privacy_requests"].append({"id": "delete-request", "user_id": owner["id"]})
        db_manager._collections["audit_logs"].append({"id": "delete-audit", "actor_id": owner["id"], "resource_id": own_post["id"], "details": "Comment created for post " + own_post["id"]})
        token = create_access_token(data={"sub": owner["id"], "role": "USER"})
        headers = {"Authorization": f"Bearer {token}"}
        rejected = client.post("/api/v1/privacy/delete-account", headers=headers, json={"confirm_deletion": False})
        self.assertEqual(rejected.status_code, 400)
        deleted = client.post("/api/v1/privacy/delete-account", headers=headers, json={"confirm_deletion": True})
        self.assertEqual(deleted.status_code, 200)
        self.assertFalse(any(user["id"] == owner["id"] for user in db_manager._collections["users"]))
        self.assertFalse(any(item["id"] in {own_post["id"], own_comment["id"]} for item in db_manager._collections["posts"] + db_manager._collections["comments"]))
        self.assertEqual(db_manager._collections["consent_records"], [])
        self.assertEqual(db_manager._collections["privacy_requests"], [])
        audit = next(item for item in db_manager._collections["audit_logs"] if item["id"] == "delete-audit")
        self.assertEqual(audit["actor_id"], "deleted-user")
        self.assertIsNone(audit["resource_id"])
        self.assertNotIn(own_post["id"], audit["details"])

    def test_reject_requires_non_empty_meaningful_rejection_reason(self):
        admin = _seed_user("admin-req-reason", "ADMIN", "moderator")
        post = _seed_post("author-req-reason", "author1", "FLAGGED_FOR_REVIEW", "Offensive")
        token = create_access_token(data={"sub": admin["id"], "role": "ADMIN"})
        headers = {"Authorization": f"Bearer {token}"}

        for invalid_reason in [None, "", "   ", "bad", "a  b"]:
            payload = {"action": "REJECT", "confirm_action": True}
            if invalid_reason is not None:
                payload["rejection_reason"] = invalid_reason
            response = client.post(
                f"/api/v1/admin/review/{post['id']}",
                headers=headers,
                json=payload,
            )
            self.assertEqual(response.status_code, 400)
            self.assertEqual(post["moderation_status"], "FLAGGED_FOR_REVIEW")
            self.assertIsNone(post.get("rejection_reason"))

    def test_reject_persists_reason_clears_stale_explanation_and_preserves_ai_prediction(self):
        admin = _seed_user("admin-reject-post", "ADMIN", "moderator")
        post = _seed_post("author-reject-post", "author2", "FLAGGED_FOR_REVIEW", "Offensive")
        post["moderation_explanation"] = "Automated moderation is disabled. Content flagged for pending human review before publishing."
        post["moderation_recommendation"] = "REVIEW_BEFORE_PUBLISHING"
        post["ai_prediction"]["probabilities"] = {"Normal": 0.1, "Offensive": 0.87, "Hate Speech": 0.03}
        db_manager._collections["moderation_logs"].append(
            {
                "id": "log-reject-post",
                "content_id": post["id"],
                "content_type": "POST",
                "author_id": post["author_id"],
                "author_role": "USER",
                "content_preview": post["content"][:160],
                "ai_prediction": dict(post["ai_prediction"]),
                "recommendation": "REVIEW_BEFORE_PUBLISHING",
                "action_taken": "FLAGGED_FOR_REVIEW",
                "timestamp": "2026-01-01T00:00:00Z",
                "human_review": {"reviewed": False, "reviewed_by": None, "review_action": None, "reviewed_at": None},
            }
        )
        token = create_access_token(data={"sub": admin["id"], "role": "ADMIN"})

        response = client.post(
            f"/api/v1/admin/review/{post['id']}",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "action": "REJECT",
                "confirm_action": True,
                "rejection_reason": "Targeted harassment directed at another user.",
            },
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["moderation_status"], "BLOCKED")
        self.assertEqual(body["rejection_reason"], "Targeted harassment directed at another user.")
        self.assertEqual(body["human_decision"]["decision"], "BLOCKED")
        self.assertEqual(body["human_decision"]["rejection_reason"], "Targeted harassment directed at another user.")
        self.assertNotIn("reviewer_id", body["human_decision"])
        self.assertNotIn("pending human review", body["moderation_explanation"].lower())
        self.assertEqual(body["ai_prediction"]["label"], "Offensive")
        self.assertEqual(body["ai_prediction"]["probabilities"]["Offensive"], 0.87)
        self.assertEqual(post["moderation_recommendation"], "REVIEW_BEFORE_PUBLISHING")

        mod_log = db_manager._collections["moderation_logs"][0]
        self.assertEqual(mod_log["action_taken"], "BLOCKED")
        self.assertEqual(mod_log["human_review"]["decision"], "BLOCKED")
        self.assertEqual(mod_log["human_review"]["rejection_reason"], "Targeted harassment directed at another user.")
        audit = db_manager._collections["audit_logs"][-1]
        self.assertEqual(audit["event_type"], "ADMIN_REVIEW_POST")
        self.assertNotIn("Targeted harassment", audit["details"])

    def test_approve_clears_stale_pending_explanation_and_records_human_decision(self):
        admin = _seed_user("admin-approve-post", "ADMIN", "moderator")
        post = _seed_post("author-approve-post", "author3", "FLAGGED_FOR_REVIEW", "Normal")
        post["moderation_explanation"] = "Flagged for pending human review before publishing."
        token = create_access_token(data={"sub": admin["id"], "role": "ADMIN"})

        response = client.post(
            f"/api/v1/admin/review/{post['id']}",
            headers={"Authorization": f"Bearer {token}"},
            json={"action": "APPROVED", "confirm_action": True},
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["moderation_status"], "APPROVED")
        self.assertIsNone(body["rejection_reason"])
        self.assertEqual(body["human_decision"]["decision"], "APPROVED")
        self.assertNotIn("pending human review", body["moderation_explanation"].lower())
        self.assertEqual(body["ai_prediction"]["label"], "Normal")

    def test_rejection_visibility_comment_rejection_and_legacy_records(self):
        admin = _seed_user("admin-vis", "ADMIN", "moderator")
        owner = _seed_user("owner-vis", "USER", "ownervis")
        other = _seed_user("other-vis", "USER", "othervis")

        rejected_post = _seed_post(owner["id"], owner["username"], "FLAGGED_FOR_REVIEW", "Hate Speech")
        approved_post = _seed_post(owner["id"], owner["username"], "FLAGGED_FOR_REVIEW", "Normal")
        legacy_blocked = {
            "id": "legacy-blocked-post",
            "content": "Earlier rejected content without reason field",
            "content_type": "POST",
            "author_id": owner["id"],
            "author_username": owner["username"],
            "created_at": "2026-01-01T00:00:00Z",
            "ai_prediction": {"label": "Hate Speech", "predicted_class": "Hate Speech", "confidence": 0.91, "is_low_confidence": False},
            "moderation_status": "BLOCKED",
            "moderation_explanation": "Pending human review.",
            "admin_reviewed": True,
        }
        db_manager._collections["posts"].append(legacy_blocked)
        comment = _seed_comment(owner["id"], owner["username"], "FLAGGED_FOR_REVIEW", "Offensive")
        db_manager._collections["moderation_logs"].append(
            {
                "id": "log-vis-comment",
                "content_id": comment["id"],
                "content_type": "COMMENT",
                "author_id": owner["id"],
                "author_role": "USER",
                "content_preview": comment["content"][:160],
                "ai_prediction": dict(comment["ai_prediction"]),
                "recommendation": "REVIEW_BEFORE_PUBLISHING",
                "action_taken": "FLAGGED_FOR_REVIEW",
                "timestamp": "2026-01-01T00:00:00Z",
                "human_review": {"reviewed": False, "reviewed_by": None, "review_action": None, "reviewed_at": None},
            }
        )

        admin_headers = {"Authorization": f"Bearer {create_access_token(data={'sub': admin['id'], 'role': 'ADMIN'})}"}
        owner_headers = {"Authorization": f"Bearer {create_access_token(data={'sub': owner['id'], 'role': 'USER'})}"}
        other_headers = {"Authorization": f"Bearer {create_access_token(data={'sub': other['id'], 'role': 'USER'})}"}

        self.assertEqual(
            client.post(
                f"/api/v1/admin/review/{rejected_post['id']}",
                headers=admin_headers,
                json={"action": "BLOCKED", "confirm_action": True, "rejection_reason": "Abusive hate slur."},
            ).status_code,
            200,
        )
        self.assertEqual(
            client.post(
                f"/api/v1/admin/review/{approved_post['id']}",
                headers=admin_headers,
                json={"action": "APPROVED", "confirm_action": True},
            ).status_code,
            200,
        )
        self.assertEqual(
            client.post(
                f"/api/v1/admin/review/{comment['id']}?content_type=comment",
                headers=admin_headers,
                json={"action": "REJECT", "confirm_action": True, "rejection_reason": "Violates comment respect policy."},
            ).status_code,
            200,
        )

        # Public feed excludes rejected and legacy blocked posts and redacts review metadata from approved posts
        public_posts = client.get("/api/v1/posts", headers=other_headers).json()
        self.assertEqual([item["id"] for item in public_posts], [approved_post["id"]])
        self.assertIsNone(public_posts[0]["human_decision"])
        self.assertIsNone(public_posts[0]["moderation_explanation"])
        self.assertIsNone(public_posts[0]["rejection_reason"])

        # Owner dashboard sees human rejection reasons, approved decision, and deserializes legacy post cleanly
        dash = client.get("/api/v1/dashboard/me", headers=owner_headers).json()
        by_id = {item["id"]: item for item in dash["posts"]}
        self.assertEqual(by_id[rejected_post["id"]]["rejection_reason"], "Abusive hate slur.")
        self.assertEqual(by_id[approved_post["id"]]["human_decision"]["decision"], "APPROVED")
        self.assertIsNone(by_id["legacy-blocked-post"]["rejection_reason"])
        self.assertEqual(dash["comments"][0]["rejection_reason"], "Violates comment respect policy.")
        comment_history = next(
            row for row in dash["moderation_history"] if row["content_id"] == comment["id"]
        )
        self.assertEqual(
            comment_history["human_review"]["rejection_reason"],
            "Violates comment respect policy.",
        )

    def test_only_admin_or_moderator_can_review_with_reason(self):
        user = _seed_user("regular-reviewer", "USER", "regularuser")
        moderator = _seed_user("mod-reviewer", "MODERATOR", "moduser")
        post = _seed_post("author-rbac", "author4", "FLAGGED_FOR_REVIEW", "Offensive")

        user_headers = {"Authorization": f"Bearer {create_access_token(data={'sub': user['id'], 'role': 'USER'})}"}
        mod_headers = {"Authorization": f"Bearer {create_access_token(data={'sub': moderator['id'], 'role': 'MODERATOR'})}"}

        forbidden = client.post(
            f"/api/v1/admin/review/{post['id']}",
            headers=user_headers,
            json={"action": "REJECT", "confirm_action": True, "rejection_reason": "Attempted user reject"},
        )
        self.assertEqual(forbidden.status_code, 403)
        self.assertEqual(post["moderation_status"], "FLAGGED_FOR_REVIEW")

        allowed = client.post(
            f"/api/v1/admin/review/{post['id']}",
            headers=mod_headers,
            json={"action": "REJECT", "confirm_action": True, "rejection_reason": "Policy violation confirmed by moderator."},
        )
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(allowed.json()["human_decision"]["reviewer_role"], "MODERATOR")

    def test_post_idempotency_key_deduplicates_retries_and_allows_identical_posts(self):
        user = _seed_user("idem-user", "USER", "idemuser")
        token = create_access_token(data={"sub": user["id"], "role": "USER"})
        headers_key_1 = {"Authorization": f"Bearer {token}", "Idempotency-Key": "draft-key-001"}

        first = client.post("/api/v1/posts", headers=headers_key_1, json={"content": "Hello community moderation test"})
        self.assertEqual(first.status_code, 201)
        first_body = first.json()

        # Retrying the same request with the same Idempotency-Key returns the same post without creating a duplicate
        retry = client.post("/api/v1/posts", headers=headers_key_1, json={"content": "Hello community moderation test"})
        self.assertEqual(retry.status_code, 201)
        self.assertEqual(retry.json()["id"], first_body["id"])
        self.assertEqual(len([p for p in db_manager._collections["posts"] if p["author_id"] == user["id"]]), 1)
        self.assertEqual(len(db_manager._collections["moderation_logs"]), 1)

        # Reusing the same Idempotency-Key with modified content fails with 409 Conflict
        conflict = client.post("/api/v1/posts", headers=headers_key_1, json={"content": "Modified different text"})
        self.assertEqual(conflict.status_code, 409)

        # Intentionally creating another post with identical text using a fresh key (or no key) succeeds
        second = client.post(
            "/api/v1/posts",
            headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "draft-key-002"},
            json={"content": "Hello community moderation test"},
        )
        self.assertEqual(second.status_code, 201)
        self.assertNotEqual(second.json()["id"], first_body["id"])

        third = client.post(
            "/api/v1/posts",
            headers={"Authorization": f"Bearer {token}"},
            json={"content": "Hello community moderation test"},
        )
        self.assertEqual(third.status_code, 201)
        self.assertEqual(len([p for p in db_manager._collections["posts"] if p["author_id"] == user["id"]]), 3)

    def test_appeal_eligibility_and_status_consistency(self):
        admin = _seed_user("admin-appeal-guard", "ADMIN", "adminapp")
        owner = _seed_user("owner-appeal-guard", "USER", "ownerapp")
        pending_post = _seed_post(owner["id"], owner["username"], status="FLAGGED_FOR_REVIEW", label="Normal")
        approved_post = _seed_post(owner["id"], owner["username"], status="APPROVED", label="Normal")
        rejected_post = _seed_post(owner["id"], owner["username"], status="FLAGGED_FOR_REVIEW", label="Offensive")

        admin_headers = {"Authorization": f"Bearer {create_access_token(data={'sub': admin['id'], 'role': 'ADMIN'})}"}
        owner_headers = {"Authorization": f"Bearer {create_access_token(data={'sub': owner['id'], 'role': 'USER'})}"}

        # Pending initial review, approved content, and blank/short reasons are rejected
        self.assertEqual(
            client.post(f"/api/v1/posts/{pending_post['id']}/appeal", headers=owner_headers, json={"reason": "Please check"}).status_code,
            400,
        )
        self.assertEqual(
            client.post(f"/api/v1/posts/{approved_post['id']}/appeal", headers=owner_headers, json={"reason": "Please check"}).status_code,
            400,
        )
        for bad_reason in ["", "   ", "bad", "a  b", "x" * 501]:
            resp = client.post(f"/api/v1/posts/{rejected_post['id']}/appeal", headers=owner_headers, json={"reason": bad_reason})
            self.assertIn(resp.status_code, {400, 422})

        # Reject post with mandatory reason, then appeal with Idempotency-Key
        self.assertEqual(
            client.post(
                f"/api/v1/admin/review/{rejected_post['id']}",
                headers=admin_headers,
                json={"action": "BLOCKED", "confirm_action": True, "rejection_reason": "Contains direct insults."},
            ).status_code,
            200,
        )

        appealed = client.post(
            f"/api/v1/posts/{rejected_post['id']}/appeal",
            headers={**owner_headers, "Idempotency-Key": "appeal-retry-1"},
            json={"reason": "Context was misread as an insult."},
        )
        self.assertEqual(appealed.status_code, 200)
        appealed_body = appealed.json()
        self.assertEqual(appealed_body["moderation_status"], "BLOCKED")
        self.assertEqual(appealed_body["appeal_status"], "PENDING")
        self.assertEqual(appealed_body["appeal"]["appeal_reason"], "Context was misread as an insult.")
        self.assertEqual(appealed_body["appeal"]["original_rejection_reason"], "Contains direct insults.")
        self.assertEqual(appealed_body["human_decision"]["decision"], "BLOCKED")

        # Exact retry with same Idempotency-Key returns same appeal without duplicating records
        retry_appeal = client.post(
            f"/api/v1/posts/{rejected_post['id']}/appeal",
            headers={**owner_headers, "Idempotency-Key": "appeal-retry-1"},
            json={"reason": "Context was misread as an insult."},
        )
        self.assertEqual(retry_appeal.status_code, 200)
        self.assertEqual(retry_appeal.json()["appeal"]["id"], appealed_body["appeal"]["id"])
        self.assertEqual(len(db_manager._collections["appeals"]), 1)

        # Duplicate appeal with a different or missing key returns 409 Conflict
        duplicate_appeal = client.post(
            f"/api/v1/posts/{rejected_post['id']}/appeal",
            headers=owner_headers,
            json={"reason": "Submitting duplicate appeal."},
        )
        self.assertEqual(duplicate_appeal.status_code, 409)

        # Pending-appeal item stays excluded from public feed and initial review queue, and cannot bypass via /admin/review
        public_ids = [row["id"] for row in client.get("/api/v1/posts", headers=owner_headers).json()]
        self.assertEqual(public_ids, [approved_post["id"]])
        init_queue = client.get("/api/v1/admin/queue", headers=admin_headers).json()
        self.assertFalse(any(row["id"] == rejected_post["id"] for row in init_queue))
        bypass = client.post(
            f"/api/v1/admin/review/{rejected_post['id']}",
            headers=admin_headers,
            json={"action": "APPROVED", "confirm_action": True},
        )
        self.assertEqual(bypass.status_code, 409)

        # Admin moderation history and user dashboard reflect consistent pending appeal state
        admin_hist = client.get("/api/v1/admin/moderation-history", headers=admin_headers).json()
        admin_row = next(row for row in admin_hist if row["content_id"] == rejected_post["id"])
        self.assertEqual(admin_row["appeal_status"], "PENDING")
        self.assertEqual(admin_row["action_taken"], "BLOCKED")
        self.assertEqual(admin_row["human_review"]["decision"], "BLOCKED")

    def test_post_appeal_accept_and_reject_lifecycle_notifications_and_repeat_rules(self):
        from concurrent.futures import ThreadPoolExecutor

        admin = _seed_user("admin-resolve", "ADMIN", "adminres")
        moderator = _seed_user("mod-resolve", "MODERATOR", "modres")
        owner = _seed_user("owner-resolve", "USER", "ownerres")
        other = _seed_user("other-resolve", "USER", "otherres")

        post_accept = _seed_post(owner["id"], owner["username"], status="BLOCKED", label="Offensive")
        post_accept["admin_reviewed"] = True
        post_accept["rejection_reason"] = "Initial false positive block."
        post_accept["human_decision"] = {
            "decision_id": "dec-accept-1",
            "decision": "BLOCKED",
            "review_action": "CONFIRMED_BLOCK",
            "reviewer_role": "ADMIN",
            "rejection_reason": "Initial false positive block.",
            "reviewed_at": "2026-12-07T08:00:00Z",
        }
        post_accept["ai_prediction"]["probabilities"] = {"Hate Speech": 0.05, "Offensive": 0.72, "Normal": 0.23}

        post_reject = _seed_post(owner["id"], owner["username"], status="BLOCKED", label="Hate Speech")
        post_reject["admin_reviewed"] = True
        post_reject["rejection_reason"] = "Direct hate speech slur."
        post_reject["human_decision"] = {
            "decision_id": "dec-reject-1",
            "decision": "BLOCKED",
            "review_action": "CONFIRMED_BLOCK",
            "reviewer_role": "ADMIN",
            "rejection_reason": "Direct hate speech slur.",
            "reviewed_at": "2026-12-07T08:01:00Z",
        }

        admin_headers = {"Authorization": f"Bearer {create_access_token(data={'sub': admin['id'], 'role': 'ADMIN'})}"}
        mod_headers = {"Authorization": f"Bearer {create_access_token(data={'sub': moderator['id'], 'role': 'MODERATOR'})}"}
        owner_headers = {"Authorization": f"Bearer {create_access_token(data={'sub': owner['id'], 'role': 'USER'})}"}
        other_headers = {"Authorization": f"Bearer {create_access_token(data={'sub': other['id'], 'role': 'USER'})}"}

        # Concurrent appeal bursts create only one appeal
        def _send_burst():
            return client.post(
                f"/api/v1/posts/{post_accept['id']}/appeal",
                headers=owner_headers,
                json={"reason": "This was a benign quote in discussion."},
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            burst_results = list(pool.map(lambda _: _send_burst(), range(2)))
        self.assertEqual(sorted(r.status_code for r in burst_results), [200, 409])

        # Submit appeal for second post
        res_b = client.post(
            f"/api/v1/posts/{post_reject['id']}/appeal",
            headers=owner_headers,
            json={"reason": "I disagree with the block."},
        )
        self.assertEqual(res_b.status_code, 200)

        # Unauthorized user cannot list or resolve appeals
        self.assertEqual(client.get("/api/v1/admin/appeals", headers=owner_headers).status_code, 403)
        appeals_list = client.get("/api/v1/admin/appeals?status=PENDING", headers=mod_headers).json()
        self.assertEqual(len(appeals_list), 2)
        for item in appeals_list:
            self.assertNotIn("user_id", item)
            self.assertNotIn("resolved_by_id", item)

        appeal_a = next(row for row in appeals_list if row["content_id"] == post_accept["id"])
        appeal_b = next(row for row in appeals_list if row["content_id"] == post_reject["id"])

        self.assertEqual(
            client.post(
                f"/api/v1/admin/appeals/{appeal_a['id']}/resolve",
                headers=owner_headers,
                json={"action": "ACCEPT", "confirm_action": True, "decision_reason": "Trying self approve."},
            ).status_code,
            403,
        )

        # Decision reason is mandatory for BOTH ACCEPT and REJECT
        for bad_action in ("ACCEPT", "REJECT"):
            self.assertEqual(
                client.post(
                    f"/api/v1/admin/appeals/{appeal_a['id']}/resolve",
                    headers=admin_headers,
                    json={"action": bad_action, "confirm_action": True, "decision_reason": "  no  "},
                ).status_code,
                400,
            )

        # Accept first appeal by MODERATOR
        accepted = client.post(
            f"/api/v1/admin/appeals/{appeal_a['id']}/resolve",
            headers={**mod_headers, "Idempotency-Key": "resolve-a-1"},
            json={
                "action": "ACCEPT",
                "confirm_action": True,
                "decision_reason": "Reviewed context confirms educational discussion.",
            },
        )
        self.assertEqual(accepted.status_code, 200)
        accepted_body = accepted.json()
        self.assertEqual(accepted_body["status"], "ACCEPTED")
        self.assertEqual(accepted_body["content_moderation_status"], "APPROVED")
        self.assertEqual(accepted_body["original_rejection_reason"], "Initial false positive block.")
        self.assertEqual(accepted_body["resolution_reason"], "Reviewed context confirms educational discussion.")
        self.assertNotIn("resolved_by_id", accepted_body)

        # Repeated resolution without matching retry key returns 409 Conflict; matching Idempotency-Key returns same result without extra notification
        self.assertEqual(
            client.post(
                f"/api/v1/admin/appeals/{appeal_a['id']}/resolve",
                headers=admin_headers,
                json={"action": "REJECT", "confirm_action": True, "decision_reason": "Cannot flip after resolved."},
            ).status_code,
            409,
        )
        idempotent_retry = client.post(
            f"/api/v1/admin/appeals/{appeal_a['id']}/resolve",
            headers={**mod_headers, "Idempotency-Key": "resolve-a-1"},
            json={
                "action": "ACCEPT",
                "confirm_action": True,
                "decision_reason": "Reviewed context confirms educational discussion.",
            },
        )
        self.assertEqual(idempotent_retry.status_code, 200)

        # Reject second appeal and verify repeated appeal on same blocking decision is denied (409)
        rejected = client.post(
            f"/api/v1/admin/appeals/{appeal_b['id']}/resolve",
            headers=admin_headers,
            json={
                "action": "REJECT",
                "confirm_action": True,
                "decision_reason": "Slur remains harmful and violates policy.",
            },
        )
        self.assertEqual(rejected.status_code, 200)
        self.assertEqual(rejected.json()["status"], "REJECTED")
        self.assertEqual(rejected.json()["content_moderation_status"], "BLOCKED")

        _request_history.clear()
        reappeal_same_decision = client.post(
            f"/api/v1/posts/{post_reject['id']}/appeal",
            headers=owner_headers,
            json={"reason": "Second attempt on same rejection."},
        )
        self.assertEqual(reappeal_same_decision.status_code, 409)

        # Public feed includes accepted post cleanly WITHOUT leaking owner's private appeal/rejection details
        public_feed = client.get("/api/v1/posts", headers=other_headers).json()
        self.assertEqual([row["id"] for row in public_feed], [post_accept["id"]])
        self.assertIsNone(public_feed[0]["appeal"])
        self.assertIsNone(public_feed[0]["appeal_status"])
        self.assertIsNone(public_feed[0]["rejection_reason"])
        self.assertIsNone(public_feed[0]["human_decision"])

        # Original AI prediction & history remain preserved on owner dashboard
        owner_dash = client.get("/api/v1/dashboard/me", headers=owner_headers).json()
        by_id = {row["id"]: row for row in owner_dash["posts"]}
        self.assertEqual(by_id[post_accept["id"]]["ai_prediction"]["probabilities"]["Offensive"], 0.72)
        self.assertEqual(by_id[post_accept["id"]]["rejection_reason"], "Initial false positive block.")
        self.assertEqual(by_id[post_accept["id"]]["appeal"]["status"], "ACCEPTED")
        self.assertEqual(by_id[post_reject["id"]]["appeal"]["status"], "REJECTED")
        self.assertEqual(by_id[post_reject["id"]]["appeal"]["resolution_reason"], "Slur remains harmful and violates policy.")

        # Owner receives private notifications with decision_reason (no duplicates on retry; non-owner sees 0)
        owner_notifs = client.get("/api/v1/notifications", headers=owner_headers).json()["notifications"]
        appeal_notifs = [n for n in owner_notifs if n["kind"] in {"APPEAL_ACCEPTED", "APPEAL_REJECTED"}]
        self.assertEqual(len(appeal_notifs), 2)
        self.assertEqual(
            {n["decision_reason"] for n in appeal_notifs},
            {"Reviewed context confirms educational discussion.", "Slur remains harmful and violates policy."},
        )
        self.assertEqual(client.get("/api/v1/notifications", headers=other_headers).json()["notifications"], [])

        # Audit logs recorded without exposing private appeal/decision text or reviewer IDs in details
        appeal_audits = [l for l in db_manager._collections["audit_logs"] if l["event_type"] in {"ADMIN_APPEAL_ACCEPTED", "ADMIN_APPEAL_REJECTED"}]
        self.assertEqual(len(appeal_audits), 2)
        for a in appeal_audits:
            self.assertNotIn("Reviewed context", a["details"])
            self.assertNotIn("Slur remains", a["details"])

        # Editing the rejected post clears appeal state and allows appealing a new blocking decision (no lifetime ban)
        _request_history.clear()
        edited = client.put(
            f"/api/v1/posts/{post_reject['id']}",
            headers=owner_headers,
            data={"caption": "Clean edited content replacing the harmful post."},
        )
        self.assertEqual(edited.status_code, 200)
        self.assertIsNone(edited.json()["appeal"])
        self.assertIsNone(edited.json()["appeal_status"])

        reblocked = client.post(
            f"/api/v1/admin/review/{post_reject['id']}",
            headers=admin_headers,
            json={"action": "BLOCKED", "confirm_action": True, "rejection_reason": "New separate policy block."},
        )
        self.assertEqual(reblocked.status_code, 200)
        reappeal_new_decision = client.post(
            f"/api/v1/posts/{post_reject['id']}/appeal",
            headers=owner_headers,
            json={"reason": "Appealing the newly issued decision cleanly."},
        )
        self.assertEqual(reappeal_new_decision.status_code, 200)

    def test_comment_appeal_lifecycle_visibility_and_legacy_appeal_compatibility(self):
        admin = _seed_user("admin-comment-app", "ADMIN", "adminc")
        owner = _seed_user("owner-comment-app", "USER", "ownerc")
        other = _seed_user("other-comment-app", "USER", "otherc")

        parent_post = _seed_post(other["id"], other["username"], status="APPROVED", label="Normal")
        blocked_comment = _seed_comment(owner["id"], owner["username"], status="BLOCKED", label="Offensive")
        blocked_comment["post_id"] = parent_post["id"]
        blocked_comment["admin_reviewed"] = True
        blocked_comment["rejection_reason"] = "Comment judged rude."
        blocked_comment["human_decision"] = {
            "decision_id": "comment-block-1",
            "decision": "BLOCKED",
            "review_action": "CONFIRMED_BLOCK",
            "reviewer_role": "ADMIN",
            "rejection_reason": "Comment judged rude.",
            "reviewed_at": "2026-12-07T08:00:00Z",
        }

        admin_headers = {"Authorization": f"Bearer {create_access_token(data={'sub': admin['id'], 'role': 'ADMIN'})}"}
        owner_headers = {"Authorization": f"Bearer {create_access_token(data={'sub': owner['id'], 'role': 'USER'})}"}
        other_headers = {"Authorization": f"Bearer {create_access_token(data={'sub': other['id'], 'role': 'USER'})}"}

        # Comment appeal rejected if unauthorized
        self.assertEqual(
            client.post(f"/api/v1/comments/{blocked_comment['id']}/appeal", headers=other_headers, json={"reason": "Not mine"}).status_code,
            403,
        )

        # Submit valid comment appeal -> stays BLOCKED & hidden from public post comments/count
        submitted = client.post(
            f"/api/v1/comments/{blocked_comment['id']}/appeal",
            headers=owner_headers,
            json={"reason": "Friendly idiom misunderstood."},
        )
        self.assertEqual(submitted.status_code, 200)
        self.assertEqual(submitted.json()["moderation_status"], "BLOCKED")
        self.assertEqual(submitted.json()["appeal_status"], "PENDING")
        self.assertEqual(client.get(f"/api/v1/comments/post/{parent_post['id']}", headers=other_headers).json(), [])

        # Accept comment appeal -> becomes visible ONLY while parent post is APPROVED/viewable (and non-owner sees no appeal data)
        appeal_row = client.get("/api/v1/admin/appeals?status=PENDING&content_type=comment", headers=admin_headers).json()[0]
        accepted = client.post(
            f"/api/v1/admin/appeals/{appeal_row['id']}/resolve",
            headers=admin_headers,
            json={"action": "ACCEPT", "confirm_action": True, "decision_reason": "Harmless idiom confirmed."},
        )
        self.assertEqual(accepted.status_code, 200)

        public_comments = client.get(f"/api/v1/comments/post/{parent_post['id']}", headers=other_headers).json()
        self.assertEqual(len(public_comments), 1)
        self.assertIsNone(public_comments[0]["appeal"])
        self.assertIsNone(public_comments[0]["rejection_reason"])

        # If parent post becomes unapproved (BLOCKED), accepted comment is NOT publicly visible
        parent_post["moderation_status"] = "BLOCKED"
        self.assertEqual(
            client.get(f"/api/v1/comments/post/{parent_post['id']}", headers=other_headers).status_code,
            404,
        )

        # Legacy appealed post compatibility (FLAGGED_FOR_REVIEW with prior BLOCKED decision & no appeals record)
        legacy_post = {
            "id": "legacy-appealed-post-3a2",
            "content": "Legacy appealed content missing appeal_reason",
            "content_type": "POST",
            "author_id": owner["id"],
            "author_username": owner["username"],
            "created_at": "2026-12-07T07:54:00Z",
            "updated_at": "2026-12-07T07:59:00Z",
            "ai_prediction": {"label": "Offensive", "predicted_class": "Offensive", "confidence": 0.85, "is_low_confidence": False},
            "moderation_status": "FLAGGED_FOR_REVIEW",
            "moderation_explanation": "Rejected by moderator: legacy block reason",
            "rejection_reason": "legacy block reason",
            "appeal_requested_at": "2026-12-07T07:59:58Z",
            "admin_reviewed": False,
            "human_decision": {
                "decision": "BLOCKED",
                "review_action": "CONFIRMED_BLOCK",
                "reviewer_role": "ADMIN",
                "rejection_reason": "legacy block reason",
                "reviewed_at": "2026-12-07T07:57:53Z",
            },
        }
        db_manager._collections["posts"].append(legacy_post)

        # Legacy appealed post does not leak to public feed, cannot bypass via /admin/review, and appears in Admin Appeals queue
        self.assertEqual(client.get("/api/v1/posts", headers=other_headers).json(), [])
        self.assertEqual(
            client.post(f"/api/v1/admin/review/{legacy_post['id']}", headers=admin_headers, json={"action": "APPROVED", "confirm_action": True}).status_code,
            409,
        )
        legacy_queue = client.get("/api/v1/admin/appeals?status=PENDING&content_type=post", headers=admin_headers).json()
        legacy_entry = next(r for r in legacy_queue if r["content_id"] == legacy_post["id"])
        self.assertTrue(legacy_entry["is_legacy_appeal"])
        self.assertIsNone(legacy_entry["appeal_reason"])
        self.assertEqual(legacy_entry["original_rejection_reason"], "legacy block reason")

        resolved_legacy = client.post(
            f"/api/v1/admin/appeals/{legacy_entry['id']}/resolve",
            headers=admin_headers,
            json={"action": "REJECT", "confirm_action": True, "decision_reason": "Legacy block upheld on review."},
        )
        self.assertEqual(resolved_legacy.status_code, 200)
        self.assertEqual(resolved_legacy.json()["status"], "REJECTED")
        self.assertEqual(resolved_legacy.json()["content_moderation_status"], "BLOCKED")


if __name__ == "__main__":
    unittest.main()
