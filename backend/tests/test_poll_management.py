from io import BytesIO
import os
import sys
import unittest
import pdfplumber
from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import Config
from app import create_app
from app.extensions import db
from app.models import Poll, PollOption, PollRound, PollVote, User
from app.roles import EMPLOYEE, FINANCE_ACCOUNTS, HR_OPERATIONS, MANAGER, SUPER_ADMIN


FIXED_NOW = datetime(2026, 4, 4, 6, 30, tzinfo=ZoneInfo("UTC"))


class PollTestConfig(Config):
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    TESTING = True


class PollManagementTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(PollTestConfig)
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        self.manager = self.add_user("manager", "Poll Manager", MANAGER)
        self.finance = self.add_user("finance", "Poll Finance", FINANCE_ACCOUNTS)
        self.superadmin = self.add_user("superadmin", "Poll Superadmin", SUPER_ADMIN)
        self.hr_ops = self.add_user("hrops", "Poll HR Ops", HR_OPERATIONS)
        self.employee = self.add_user("employee", "Asha Employee", EMPLOYEE)
        self.other_employee = self.add_user("other", "Zara Employee", EMPLOYEE)
        db.session.commit()
        self.client = self.app.test_client()
        self.headers = {
            "manager": self.login(self.manager),
            "finance": self.login(self.finance),
            "superadmin": self.login(self.superadmin),
            "hrops": self.login(self.hr_ops),
            "employee": self.login(self.employee),
            "other": self.login(self.other_employee),
        }

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()

    def add_user(self, code, name, role):
        user = User(
            employee_code=code,
            full_name=name,
            email=f"{code}@test.local",
            role=role,
        )
        user.set_password("test-password")
        db.session.add(user)
        db.session.flush()
        return user

    def login(self, user):
        response = self.client.post(
            "/api/auth/login",
            json={"email": user.email, "password": "test-password"},
        )
        self.assertEqual(response.status_code, 200)
        return {"Authorization": f"Bearer {response.get_json()['access_token']}"}

    def request_at_fixed_time(self, method, url, **kwargs):
        return self.request_at_time(FIXED_NOW.replace(tzinfo=None), method, url, **kwargs)

    def request_at_time(self, current, method, url, **kwargs):
        with (
            patch("app.routes.polls.poll_now_utc", return_value=current),
            patch("app.utils.polls.poll_now_utc", return_value=current),
        ):
            return getattr(self.client, method)(url, **kwargs)

    def payload(self, **overrides):
        result = {
            "title": "Preferred Work Arrangement",
            "description": "Choose your preference.",
            "options": [{"label": "Office"}, {"label": "Hybrid"}],
            "start_at": "2026-04-04T06:00:00Z",
            "end_at": "2026-04-05T06:00:00Z",
            "publish": True,
        }
        result.update(overrides)
        return result

    def create_poll(self, headers=None, **overrides):
        return self.request_at_fixed_time(
            "post",
            "/api/polls",
            headers=headers or self.headers["manager"],
            json=self.payload(**overrides),
        )

    def test_only_named_roles_can_manage_polls(self):
        for role in ("manager", "finance", "superadmin", "hrops"):
            self.assertEqual(
                self.request_at_fixed_time(
                    "get", "/api/polls?scope=manage", headers=self.headers[role],
                ).status_code,
                200,
            )
        self.assertEqual(
            self.client.get("/api/polls?scope=manage", headers=self.headers["employee"]).status_code,
            403,
        )
        self.assertEqual(
            self.client.post("/api/polls", headers=self.headers["employee"], json=self.payload()).status_code,
            403,
        )

    def test_voting_privacy_duplicate_prevention_and_results_calculations(self):
        poll = self.create_poll().get_json()
        poll_id = poll["id"]
        employee_polls = self.client.get("/api/polls", headers=self.headers["employee"]).get_json()
        self.assertEqual([item["id"] for item in employee_polls], [poll_id])
        self.assertNotIn("votes", employee_polls[0]["options"][0])

        vote = self.request_at_fixed_time(
            "post",
            f"/api/polls/{poll_id}/votes",
            headers=self.headers["employee"],
            json={"option_id": poll["options"][0]["id"], "comment": "Works for me"},
        )
        self.assertEqual(vote.status_code, 200)
        self.assertEqual(vote.get_json()["selected_option_id"], poll["options"][0]["id"])
        self.assertEqual(
            self.request_at_fixed_time(
                "post",
                f"/api/polls/{poll_id}/votes",
                headers=self.headers["employee"],
                json={"option_id": poll["options"][1]["id"]},
            ).status_code,
            409,
        )
        vote_record = PollVote.query.filter_by(poll_id=poll_id, user_id=self.employee.id).first()
        vote_record_id = vote_record.id
        edited_response = self.request_at_fixed_time(
            "put",
            f"/api/polls/{poll_id}/votes",
            headers=self.headers["employee"],
            json={"option_id": poll["options"][1]["id"], "comment": "Updated preference"},
        )
        self.assertEqual(edited_response.status_code, 200)
        self.assertEqual(edited_response.get_json()["selected_option_id"], poll["options"][1]["id"])
        self.assertEqual(PollVote.query.filter_by(poll_id=poll_id).count(), 1)
        self.assertEqual(PollVote.query.filter_by(poll_id=poll_id).first().id, vote_record_id)

        updated_rows = self.client.get(
            f"/api/polls/{poll_id}/responses?option_id={poll['options'][1]['id']}",
            headers=self.headers["manager"],
        ).get_json()
        self.assertEqual(len(updated_rows), 1)
        self.assertEqual(updated_rows[0]["selected_option"], "Hybrid")
        self.assertEqual(updated_rows[0]["comment"], "Updated preference")

        unauthorized_edit = self.request_at_fixed_time(
            "put",
            f"/api/polls/{poll_id}/votes",
            headers=self.headers["other"],
            json={"option_id": poll["options"][0]["id"], "comment": "Not mine"},
        )
        self.assertEqual(unauthorized_edit.status_code, 404)
        self.assertEqual(
            self.request_at_fixed_time(
                "delete",
                f"/api/polls/{poll_id}/votes",
                headers=self.headers["other"],
            ).status_code,
            404,
        )

        edited_results = self.request_at_fixed_time(
            "get", f"/api/polls/{poll_id}/results", headers=self.headers["manager"],
        ).get_json()
        self.assertEqual(edited_results["total_votes"], 1)
        self.assertEqual(edited_results["options"][0]["votes"], 0)
        self.assertEqual(edited_results["options"][1]["votes"], 1)
        self.assertEqual(edited_results["not_voted"], 5)
        self.assertEqual(edited_results["participation_percentage"], 16.7)

        deleted = self.request_at_fixed_time(
            "delete",
            f"/api/polls/{poll_id}/votes",
            headers=self.headers["employee"],
        )
        self.assertEqual(deleted.status_code, 200)
        deleted_results = self.request_at_fixed_time(
            "get", f"/api/polls/{poll_id}/results", headers=self.headers["manager"],
        ).get_json()
        self.assertEqual(deleted_results["total_votes"], 0)
        self.assertEqual(deleted_results["not_voted"], 6)
        self.assertEqual(deleted_results["participation_percentage"], 0)
        self.assertTrue(all(item["votes"] == 0 for item in deleted_results["options"]))

        self.request_at_fixed_time(
            "post",
            f"/api/polls/{poll_id}/votes",
            headers=self.headers["employee"],
            json={"option_id": poll["options"][0]["id"], "comment": "Submitted again"},
        )
        self.request_at_fixed_time(
            "put",
            f"/api/polls/{poll_id}/votes",
            headers=self.headers["employee"],
            json={"option_id": poll["options"][1]["id"], "comment": "Edited again"},
        )
        resubmitted = self.request_at_fixed_time(
            "put",
            f"/api/polls/{poll_id}/votes",
            headers=self.headers["employee"],
            json={"option_id": poll["options"][0]["id"], "comment": "Latest response"},
        )
        self.assertEqual(resubmitted.status_code, 200)
        self.assertEqual(PollVote.query.filter_by(poll_id=poll_id).count(), 1)
        latest_rows = self.client.get(
            f"/api/polls/{poll_id}/responses?search=Asha",
            headers=self.headers["finance"],
        ).get_json()
        self.assertEqual(len(latest_rows), 1)
        self.assertEqual(latest_rows[0]["selected_option"], "Office")
        self.assertEqual(latest_rows[0]["comment"], "Latest response")

        self.assertEqual(
            self.client.get(f"/api/polls/{poll_id}/results", headers=self.headers["employee"]).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(f"/api/polls/{poll_id}/responses", headers=self.headers["employee"]).status_code,
            403,
        )

        results = self.request_at_fixed_time(
            "get", f"/api/polls/{poll_id}/results", headers=self.headers["manager"],
        ).get_json()
        self.assertEqual(results["eligible_employees"], 6)
        self.assertEqual(results["total_votes"], 1)
        self.assertEqual(results["not_voted"], 5)
        self.assertEqual(results["participation_percentage"], 16.7)
        self.assertEqual(results["options"][0]["percentage"], 100)

        response_rows = self.client.get(
            f"/api/polls/{poll_id}/responses?search=Asha&option_id={poll['options'][0]['id']}",
            headers=self.headers["finance"],
        ).get_json()
        self.assertEqual(len(response_rows), 1)
        self.assertEqual(response_rows[0]["employee_name"], "Asha Employee")
        self.assertEqual(response_rows[0]["comment"], "Latest response")

    def test_edit_preserves_votes_and_does_not_remove_voted_options(self):
        poll = self.create_poll().get_json()
        first_option = poll["options"][0]
        self.request_at_fixed_time(
            "post",
            f"/api/polls/{poll['id']}/votes",
            headers=self.headers["employee"],
            json={"option_id": first_option["id"]},
        )
        edited = self.request_at_fixed_time(
            "put",
            f"/api/polls/{poll['id']}",
            headers=self.headers["manager"],
            json=self.payload(
                title="Updated question",
                options=[{"id": item["id"], "label": item["label"]} for item in poll["options"]],
            ),
        )
        self.assertEqual(edited.status_code, 200)
        self.assertTrue(edited.get_json()["has_voted"] is False)
        self.assertEqual(PollVote.query.filter_by(poll_id=poll["id"]).count(), 1)

        removed_voted = self.request_at_fixed_time(
            "put",
            f"/api/polls/{poll['id']}",
            headers=self.headers["manager"],
            json=self.payload(
                options=[
                    {"id": poll["options"][1]["id"], "label": poll["options"][1]["label"]},
                    {"label": "Work from home"},
                ],
            ),
        )
        self.assertEqual(removed_voted.status_code, 400)
        self.assertIn("cannot be removed", removed_voted.get_json()["message"])
        self.assertIsNotNone(db.session.get(PollOption, first_option["id"]))

    def test_drafts_auto_close_and_manual_close_stop_votes(self):
        draft = self.create_poll(publish=False).get_json()
        self.assertEqual(draft["status"], "draft")
        self.assertEqual(
            [item["id"] for item in self.client.get("/api/polls", headers=self.headers["employee"]).get_json()],
            [],
        )

        upcoming = self.create_poll(
            title="Upcoming poll",
            start_at="2026-04-04T07:00:00Z",
            end_at="2026-04-05T07:00:00Z",
        ).get_json()
        self.assertEqual(upcoming["status"], "upcoming")

        ended = self.create_poll(
            title="Closed by time",
            start_at="2026-04-04T03:00:00Z",
            end_at="2026-04-04T04:00:00Z",
        ).get_json()
        self.assertEqual(ended["status"], "closed")
        denied_vote = self.request_at_fixed_time(
            "post",
            f"/api/polls/{ended['id']}/votes",
            headers=self.headers["employee"],
            json={"option_id": ended["options"][0]["id"]},
        )
        self.assertEqual(denied_vote.status_code, 409)

        active = self.create_poll(title="Manual close").get_json()
        self.request_at_fixed_time(
            "post",
            f"/api/polls/{active['id']}/votes",
            headers=self.headers["employee"],
            json={"option_id": active["options"][0]["id"]},
        )
        self.assertEqual(
            self.client.post(
                f"/api/polls/{active['id']}/close",
                headers=self.headers["hrops"],
            ).status_code,
            200,
        )
        self.assertEqual(
            self.request_at_fixed_time(
                "post",
                f"/api/polls/{active['id']}/votes",
                headers=self.headers["employee"],
                json={"option_id": active["options"][0]["id"]},
            ).status_code,
            409,
        )
        self.assertEqual(
            self.client.put(
                f"/api/polls/{active['id']}/votes",
                headers=self.headers["employee"],
                json={"option_id": active["options"][1]["id"]},
            ).status_code,
            409,
        )
        self.assertEqual(
            self.client.delete(
                f"/api/polls/{active['id']}/votes",
                headers=self.headers["employee"],
            ).status_code,
            409,
        )

    def test_publishing_requires_dates_and_two_options(self):
        missing_dates = self.create_poll(start_at=None)
        self.assertEqual(missing_dates.status_code, 400)
        one_option = self.create_poll(options=[{"label": "Only option"}])
        self.assertEqual(one_option.status_code, 400)

    def test_no_expiry_poll_remains_open_and_can_be_closed_manually(self):
        created = self.create_poll(no_expiry=True, end_at=None)
        self.assertEqual(created.status_code, 201)
        poll = created.get_json()
        self.assertIsNone(poll["end_at"])
        self.assertTrue(poll["no_expiry"])
        self.assertEqual(poll["status"], "active")
        vote = self.request_at_fixed_time(
            "post",
            f"/api/polls/{poll['id']}/votes",
            headers=self.headers["employee"],
            json={"option_id": poll["options"][0]["id"]},
        )
        self.assertEqual(vote.status_code, 200)
        closed = self.client.post(
            f"/api/polls/{poll['id']}/close",
            headers=self.headers["manager"],
        )
        self.assertEqual(closed.status_code, 200)
        self.assertEqual(closed.get_json()["status"], "closed")

    def test_scheduled_polls_are_hidden_until_internal_publisher_runs(self):
        past_schedule = self.create_poll(
            publish=False,
            no_expiry=True,
            end_at=None,
            scheduled_publish_at="2026-04-04T06:30:00Z",
        )
        self.assertEqual(past_schedule.status_code, 400)
        scheduled_at = "2026-04-04T07:00:00Z"
        poll = self.create_poll(
            title="Scheduled poll",
            publish=False,
            no_expiry=True,
            end_at=None,
            start_at="2026-04-04T07:30:00Z",
            scheduled_publish_at=scheduled_at,
        )
        self.assertEqual(poll.status_code, 201)
        scheduled = poll.get_json()
        self.assertEqual(scheduled["status"], "scheduled")
        self.assertNotIn(
            scheduled["id"],
            [item["id"] for item in self.request_at_fixed_time(
                "get", "/api/polls", headers=self.headers["employee"],
            ).get_json()],
        )
        manage = self.request_at_fixed_time(
            "get", "/api/polls?scope=manage&status=scheduled",
            headers=self.headers["manager"],
        ).get_json()
        self.assertEqual([item["id"] for item in manage["items"]], [scheduled["id"]])

        updated_payload = self.payload(
            title="Updated scheduled poll",
            publish=False,
            no_expiry=True,
            end_at=None,
            start_at="2026-04-04T07:30:00Z",
            scheduled_publish_at=scheduled_at,
        )
        updated = self.request_at_fixed_time(
            "put",
            f"/api/polls/{scheduled['id']}",
            headers=self.headers["manager"],
            json=updated_payload,
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.get_json()["title"], "Updated scheduled poll")

        cancelled = self.client.post(
            f"/api/polls/{scheduled['id']}/cancel-schedule",
            headers=self.headers["manager"],
        )
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(cancelled.get_json()["status"], "draft")

        due = self.create_poll(
            title="Due scheduled poll",
            publish=False,
            no_expiry=True,
            end_at=None,
            start_at="2026-04-04T07:30:00Z",
            scheduled_publish_at=scheduled_at,
        ).get_json()
        self.assertEqual(self.client.post(
            "/api/polls/internal/publish-scheduled",
            headers={"X-Internal-Secret": "wrong"},
        ).status_code, 403)
        with (
            patch("app.routes.polls.poll_now_utc", return_value=datetime(2026, 4, 4, 7, 0)),
            patch("app.utils.polls.poll_now_utc", return_value=datetime(2026, 4, 4, 7, 0)),
        ):
            published = self.client.post(
                "/api/polls/internal/publish-scheduled",
                headers={"X-Internal-Secret": self.app.config["INTERNAL_TASK_SECRET"]},
            )
        self.assertEqual(published.status_code, 200)
        self.assertEqual(published.get_json()["published"], 1)
        visible = self.request_at_fixed_time(
            "get", "/api/polls", headers=self.headers["employee"],
        ).get_json()
        visible_poll = next(item for item in visible if item["id"] == due["id"])
        self.assertEqual(visible_poll["status"], "upcoming")

    def test_server_side_poll_pagination_search_and_status_filter(self):
        for index in range(25):
            db.session.add(Poll(
                title=f"Page Poll {index:02d}",
                description="Pagination test",
                start_at=FIXED_NOW.replace(tzinfo=None),
                is_published=True,
                created_by=self.manager.id,
            ))
        for index in range(3):
            db.session.add(Poll(
                title=f"Draft Poll {index}",
                created_by=self.manager.id,
            ))
        db.session.commit()

        first_page = self.request_at_fixed_time(
            "get", "/api/polls?scope=manage&page=1&page_size=10&status=active",
            headers=self.headers["manager"],
        ).get_json()
        self.assertEqual(first_page["total"], 25)
        self.assertEqual(first_page["page"], 1)
        self.assertEqual(first_page["page_size"], 10)
        self.assertEqual(first_page["total_pages"], 3)
        self.assertEqual(len(first_page["items"]), 10)

        second_page = self.request_at_fixed_time(
            "get", "/api/polls?scope=manage&page=2&page_size=20&status=active",
            headers=self.headers["manager"],
        ).get_json()
        self.assertEqual(second_page["total"], 25)
        self.assertEqual(second_page["page"], 2)
        self.assertEqual(len(second_page["items"]), 5)

        fifty_per_page = self.request_at_fixed_time(
            "get", "/api/polls?scope=manage&page_size=50&search=Page%20Poll%200&status=active",
            headers=self.headers["manager"],
        ).get_json()
        self.assertEqual(fifty_per_page["total"], 10)
        self.assertEqual(len(fifty_per_page["items"]), 10)

        drafts = self.request_at_fixed_time(
            "get", "/api/polls?scope=manage&status=draft&page_size=10",
            headers=self.headers["manager"],
        ).get_json()
        self.assertEqual(drafts["total"], 3)
        self.assertEqual(len(drafts["items"]), 3)
        self.assertEqual(
            self.client.get(
                "/api/polls?scope=manage&page_size=15",
                headers=self.headers["manager"],
            ).status_code,
            400,
        )

    def test_authorized_pdf_exports_include_all_individual_responses(self):
        active = self.create_poll(
            title="PDF active no expiry",
            no_expiry=True,
            end_at=None,
        ).get_json()
        for employee, comment, index in (
            (self.employee, "Asha PDF comment", 0),
            (self.other_employee, "Zara PDF comment", 1),
        ):
            self.request_at_fixed_time(
                "post",
                f"/api/polls/{active['id']}/votes",
                headers=self.headers["employee" if employee == self.employee else "other"],
                json={"option_id": active["options"][index]["id"], "comment": comment},
            )
        response = self.client.get(
            f"/api/polls/{active['id']}/export.pdf",
            headers=self.headers["finance"],
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/pdf")
        with pdfplumber.open(BytesIO(response.data)) as pdf:
            text = "\n".join(page.extract_text() or "" for page in pdf.pages)
        self.assertIn("No Expiry", text)
        self.assertIn("Asha Employee", text)
        self.assertIn("Zara Employee", text)
        self.assertIn("Asha PDF comment", text)
        self.assertIn("Zara PDF comment", text)
        self.assertEqual(
            self.client.get(
                f"/api/polls/{active['id']}/export.pdf",
                headers=self.headers["employee"],
            ).status_code,
            403,
        )

        closed = self.create_poll(
            title="PDF closed poll",
            start_at="2026-04-04T03:00:00Z",
            end_at="2026-04-04T04:00:00Z",
        ).get_json()
        closed_pdf = self.client.get(
            f"/api/polls/{closed['id']}/export.pdf",
            headers=self.headers["manager"],
        )
        self.assertEqual(closed_pdf.status_code, 200)

    def test_closed_poll_republish_preserves_history_and_starts_new_round(self):
        created = self.create_poll(
            title="Original poll",
            no_expiry=True,
            end_at=None,
        ).get_json()
        poll_id = created["id"]
        first_option, second_option = created["options"]
        first_vote = self.request_at_fixed_time(
            "post",
            f"/api/polls/{poll_id}/votes",
            headers=self.headers["employee"],
            json={"option_id": first_option["id"], "comment": "Round one response"},
        )
        self.assertEqual(first_vote.status_code, 200)
        closed = self.client.post(
            f"/api/polls/{poll_id}/close",
            headers=self.headers["manager"],
        )
        self.assertEqual(closed.status_code, 200)
        old_published_at = Poll.query.get(poll_id).published_at

        forbidden = self.client.put(
            f"/api/polls/{poll_id}",
            headers=self.headers["employee"],
            json=self.payload(title="Unauthorized edit", no_expiry=True, end_at=None),
        )
        self.assertEqual(forbidden.status_code, 403)

        republished = self.request_at_time(
            datetime(2026, 4, 4, 6, 45),
            "put",
            f"/api/polls/{poll_id}",
            headers=self.headers["manager"],
            json=self.payload(
                title="Republished poll",
                description="New round description",
                options=[
                    {"id": first_option["id"], "label": "New office option"},
                    {"id": second_option["id"], "label": "New hybrid option"},
                ],
                no_expiry=True,
                end_at=None,
                publish=True,
                scheduled_publish_at=None,
            ),
        )
        self.assertEqual(republished.status_code, 200)
        self.assertEqual(republished.get_json()["status"], "active")
        self.assertEqual(republished.get_json()["current_round"], 2)
        self.assertGreater(
            datetime.fromisoformat(republished.get_json()["published_at"].replace("Z", "+00:00")),
            old_published_at.replace(tzinfo=ZoneInfo("UTC")),
        )
        self.assertEqual(PollVote.query.filter_by(poll_id=poll_id).count(), 1)
        self.assertEqual(PollVote.query.filter_by(poll_id=poll_id, round_number=1).count(), 1)
        self.assertEqual(PollRound.query.filter_by(poll_id=poll_id, round_number=1).count(), 1)

        current_results = self.request_at_fixed_time(
            "get", f"/api/polls/{poll_id}/results", headers=self.headers["finance"],
        ).get_json()
        self.assertEqual(current_results["round_number"], 2)
        self.assertEqual(current_results["total_votes"], 0)
        self.assertEqual(current_results["eligible_employees"], 6)

        new_vote = self.request_at_time(
            datetime(2026, 4, 4, 6, 45),
            "post",
            f"/api/polls/{poll_id}/votes",
            headers=self.headers["employee"],
            json={"option_id": second_option["id"], "comment": "Round two response"},
        )
        self.assertEqual(new_vote.status_code, 200)
        self.assertEqual(PollVote.query.filter_by(poll_id=poll_id).count(), 2)

        current_results = self.request_at_time(
            datetime(2026, 4, 4, 6, 45),
            "get", f"/api/polls/{poll_id}/results", headers=self.headers["finance"],
        ).get_json()
        self.assertEqual(current_results["total_votes"], 1)
        self.assertEqual(current_results["not_voted"], 5)
        self.assertEqual(current_results["participation_percentage"], 16.7)
        self.assertEqual(current_results["options"][1]["votes"], 1)
        historical_results = self.request_at_fixed_time(
            "get", f"/api/polls/{poll_id}/results?round=1", headers=self.headers["finance"],
        ).get_json()
        self.assertEqual(historical_results["poll"]["title"], "Original poll")
        self.assertEqual(historical_results["total_votes"], 1)
        self.assertEqual(historical_results["options"][0]["label"], "Office")
        historical_responses = self.client.get(
            f"/api/polls/{poll_id}/responses?round=1",
            headers=self.headers["manager"],
        ).get_json()
        self.assertEqual(historical_responses[0]["selected_option"], "Office")
        self.assertEqual(historical_responses[0]["comment"], "Round one response")

        historical_pdf = self.client.get(
            f"/api/polls/{poll_id}/export.pdf?round=1",
            headers=self.headers["manager"],
        )
        with pdfplumber.open(BytesIO(historical_pdf.data)) as pdf:
            historical_text = "\n".join(page.extract_text() or "" for page in pdf.pages)
        self.assertIn("Original poll", historical_text)
        self.assertIn("Office", historical_text)

    def test_closed_poll_can_be_scheduled_and_voted_in_after_publication(self):
        poll = self.create_poll(
            title="Scheduled next round",
            no_expiry=True,
            end_at=None,
        ).get_json()
        self.request_at_fixed_time(
            "post",
            f"/api/polls/{poll['id']}/votes",
            headers=self.headers["employee"],
            json={"option_id": poll["options"][0]["id"], "comment": "Old round"},
        )
        self.client.post(
            f"/api/polls/{poll['id']}/close",
            headers=self.headers["manager"],
        )
        scheduled = self.request_at_fixed_time(
            "put",
            f"/api/polls/{poll['id']}",
            headers=self.headers["hrops"],
            json=self.payload(
                title="Scheduled next round",
                no_expiry=True,
                end_at=None,
                start_at="2026-04-04T06:00:00Z",
                options=[
                    {"id": option["id"], "label": option["label"]}
                    for option in poll["options"]
                ],
                publish=False,
                scheduled_publish_at="2026-04-04T07:00:00Z",
            ),
        )
        self.assertEqual(scheduled.status_code, 200)
        self.assertEqual(scheduled.get_json()["status"], "scheduled")
        self.assertEqual(scheduled.get_json()["current_round"], 2)
        employee_polls = self.request_at_fixed_time(
            "get", "/api/polls", headers=self.headers["employee"],
        ).get_json()
        self.assertNotIn(poll["id"], [item["id"] for item in employee_polls])
        before_publication_vote = self.request_at_fixed_time(
            "post",
            f"/api/polls/{poll['id']}/votes",
            headers=self.headers["employee"],
            json={"option_id": poll["options"][0]["id"]},
        )
        self.assertEqual(before_publication_vote.status_code, 404)

        with (
            patch("app.routes.polls.poll_now_utc", return_value=datetime(2026, 4, 4, 7, 0)),
            patch("app.utils.polls.poll_now_utc", return_value=datetime(2026, 4, 4, 7, 0)),
        ):
            published = self.client.post(
                "/api/polls/internal/publish-scheduled",
                headers={"X-Internal-Secret": self.app.config["INTERNAL_TASK_SECRET"]},
            )
        self.assertEqual(published.status_code, 200)
        self.assertEqual(published.get_json()["published"], 1)
        with (
            patch("app.routes.polls.poll_now_utc", return_value=datetime(2026, 4, 4, 7, 0)),
            patch("app.utils.polls.poll_now_utc", return_value=datetime(2026, 4, 4, 7, 0)),
        ):
            new_vote = self.client.post(
                f"/api/polls/{poll['id']}/votes",
                headers=self.headers["employee"],
                json={"option_id": poll["options"][1]["id"], "comment": "New round"},
            )
        self.assertEqual(new_vote.status_code, 200)
        self.assertEqual(PollVote.query.filter_by(poll_id=poll["id"], round_number=1).count(), 1)
        self.assertEqual(PollVote.query.filter_by(poll_id=poll["id"], round_number=2).count(), 1)

    def test_dashboard_includes_published_polls(self):
        self.create_poll()
        with patch("app.utils.official_announcements.now_ist", return_value=FIXED_NOW.astimezone(ZoneInfo("Asia/Kolkata"))):
            response = self.client.get("/api/dashboard/summary", headers=self.headers["employee"])
        self.assertEqual(response.status_code, 200)
        poll_items = [item for item in response.get_json()["recent_announcements"] if item["kind"] == "poll"]
        self.assertEqual(len(poll_items), 1)
        self.assertEqual(poll_items[0]["title"], "Preferred Work Arrangement")


if __name__ == "__main__":
    unittest.main()
