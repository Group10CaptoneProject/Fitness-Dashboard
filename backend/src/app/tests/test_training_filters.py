"""Regression coverage for the Training Plan preview query parameters."""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

import pandas as pd
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import RandomForestClassifier as recommendations
from app.db import UserProfile, get_db
from app.routes import profile
from app.security import get_current_user


class TrainingFilterTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(recommendations.router)
        app.include_router(profile.router)
        self.user_id = uuid4()
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(user_id=self.user_id)

        self.saved_exercises = []
        self.database = AsyncMock()
        self.database.execute.side_effect = lambda query: Mock(
            all=Mock(return_value=self.saved_exercises)
        )

        async def database():
            yield self.database

        app.dependency_overrides[get_db] = database
        self.client = TestClient(app)
        catalog = pd.DataFrame([
            dict(exercise_id="curl", exercise_name="Dumbbell curl", required_equipment=("dumbbells",),
                 muscle_group=("biceps",), targeted_muscles=("biceps",), gif_url=None),
            dict(exercise_id="pull", exercise_name="Bodyweight pull-up", required_equipment=("bodyweight",),
                 muscle_group=("back",), targeted_muscles=("lats",), gif_url=None),
            dict(exercise_id="squat", exercise_name="Squat", required_equipment=("bodyweight",),
                 muscle_group=("quads",), targeted_muscles=("quadriceps",), gif_url="https://example.com/squat.gif"),
            dict(exercise_id="crunch", exercise_name="Crunch", required_equipment=("bodyweight",),
                 muscle_group=("abs",), targeted_muscles=("abdominals",), gif_url=None),
        ])
        mocks = {
            "fetch_and_cache_exercises": AsyncMock(),
            "get_exercise_stats": lambda: catalog,
            "get_rejected_exercises": AsyncMock(return_value=pd.DataFrame(columns=["exercise_id"])),
            "get_user_profile": AsyncMock(return_value=SimpleNamespace(
                primary_goal="hypertrophy", equipment_available=["dumbbells", "bodyweight"])),
            "get_fitness_profile": AsyncMock(return_value=SimpleNamespace(weekly_split={"monday": ["biceps"]})),
            "get_entries_by_id": AsyncMock(return_value=pd.DataFrame()),
        }
        for name, value in mocks.items():
            patcher = patch.object(recommendations, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def request(self, **params):
        return self.client.get("/analytics/exercise-recommendation", params={"target_date": "2026-11-02", **params})

    def test_focus_overrides_saved_split(self):
        for focus, expected in [("upper_body", {"curl", "pull"}), ("lower_body", {"squat"}), ("cardio_core", {"crunch"})]:
            with self.subTest(focus=focus):
                response = self.request(focus=focus)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual({item["id"] for item in response.json()["recommendations"]}, expected)
        self.assertEqual([item["id"] for item in self.request().json()["recommendations"]], ["curl"])

    def test_goal_changes_ranking_and_prescription(self):
        for goal, first, prescription in [("hypertrophy", "curl", (3, 8, 120)),
                                           ("endurance", "pull", (3, 15, 60)),
                                           ("healthy_lifestyle", "pull", (2, 10, 90))]:
            with self.subTest(goal=goal):
                item = self.request(goal=goal, focus="upper_body").json()["recommendations"][0]
                self.assertEqual(item["id"], first)
                self.assertEqual((item["sets"], item["reps"], item["rest_seconds"]), prescription)

    def test_equipment_preview_and_invalid_filters(self):
        items = self.request(focus="upper_body", equipment="bodyweight").json()["recommendations"]
        self.assertEqual([item["id"] for item in items], ["pull"])
        self.assertEqual(self.request(equipment="").json()["recommendations"], [])
        self.assertEqual(self.request(goal="invalid").status_code, 422)
        self.assertEqual(self.request(focus="invalid").status_code, 422)

    def test_equipment_from_recommendations_can_be_saved_to_profile(self):
        saved_profile = UserProfile(
            user_id=self.user_id,
            primary_goal="hypertrophy",
            experience_level="beginner",
            equipment_available=["dumbbell", "Resistance Bands", "cables"],
            preferred_workout_days=["monday"],
            session_duration=60,
        )
        with patch.object(recommendations, "get_user_profile", AsyncMock(return_value=saved_profile)):
            response = self.request()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([item["id"] for item in response.json()["recommendations"]], ["curl"])
        equipment = response.json()["equipment_available"]
        self.assertEqual(equipment, ["dumbbells", "resistance_bands", "cable"])

        self.database.execute.side_effect = None
        self.database.execute.return_value = Mock(scalar_one_or_none=Mock(return_value=saved_profile))
        selected_equipment = equipment + ["barbell"]
        response = self.client.patch("/profile/user-profile", json={"equipment_available": selected_equipment})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["equipment_available"], selected_equipment)
        self.assertEqual(saved_profile.equipment_available, selected_equipment)
        self.database.commit.assert_awaited_once()

    def test_saved_day_replaces_recommendations_with_training_details(self):
        self.saved_exercises = [("squat", "Squat")]
        response = self.request(focus="upper_body", equipment="")
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data["source"], "planner")
        self.assertEqual(data["recommendations"], [{
            "id": "squat",
            "name": "Squat",
            "target_muscle": ["quadriceps"],
            "equipment": ["bodyweight"],
            "gif_url": "https://example.com/squat.gif",
            "sets": 3,
            "reps": 8,
            "rest_seconds": 120,
        }])
        self.assertIn("monday", self.database.execute.call_args.args[0].compile().params.values())
