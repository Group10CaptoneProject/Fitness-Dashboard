"""Exercise catalog integration and personalized training recommendations."""
import pandas as pd 
from pathlib import Path
import httpx 
import json
import asyncio
import uuid
from datetime import date
from time import monotonic
from math import floor, isfinite
from typing import Optional
from sqlalchemy import select, text 
from fastapi import Depends, APIRouter, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload 

from .db import User, UserFitnessProfile, UserProfile, DailyEntry, TargetPlan, MuscleCategoryEnum, MuscleGroupEnum, ExperienceLevelEnum, EquipmentEnum, GoalEnum, get_db, RejectedExercise, async_session_maker
from .db import PlannedExercise
from .routes.AnalyticsRoute import generate_weekly_workout
from .analytics import get_entries_by_id, get_daily_score, get_target_plan, get_user_profile, get_rejected_exercises
from .security import get_current_user
from .routes.profile import get_fitness_profile
from .schema import RejectedExerciseCreate 
from .config.config import settings 

router = APIRouter(prefix="/analytics", tags=["Analytics & Recommendations"])

def normalized_values(value):
    """Accept API arrays and comma-separated profile values."""
    if value is None:
        return ()
    values = value if isinstance(value, (list, tuple)) else str(value).split(",")
    return tuple(str(item).strip().lower() for item in values if str(item).strip())

def normalize_equipment(equipment):
    equipment_aliases = {
        "cables": "cable",
        "dumbbell": "dumbbells",
        "barbells": "barbell",
        "kettlebell": "kettlebells",
        "band": "resistance_bands",
        "bands": "resistance_bands",
        "resistance band": "resistance_bands",
        "resistance bands": "resistance_bands",
    }

    return [
        equipment_aliases.get(eq.strip().lower(), eq.strip().lower())
        for eq in equipment
        if eq.strip()
    ]

EXERCISES_CACHE = Path(__file__).resolve().parents[2] / "exercises_cache.json"

#save api data locally
async def fetch_and_cache_exercises():
    if EXERCISES_CACHE.exists():
        return

    url = "https://raw.githubusercontent.com/yuhonas/free-exercise-db/main/dist/exercises.json/"
    headers = {
        "X-RapidAPI-Key": settings.EXERCISEDB_API_KEY,
        "X-RapidAPI-Host": "edb-with-videos-and-images-by-ascendapi.p.rapidapi.com"
    }

    async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
        try:
            response = await client.get(url, headers=headers)
            response.raise_for_status()
            exercise_data = response.json()
            if not isinstance(exercise_data, list) or not exercise_data:
                raise ValueError("Exercise service returned no exercise data")
        except (httpx.HTTPError, ValueError) as exc:
            raise HTTPException(status_code=502, detail="Exercise service is unavailable. Please try again later.") from exc

    with EXERCISES_CACHE.open("w", encoding="utf-8") as f:
        json.dump(exercise_data, f)
    print("Successfully cached exercises locally!")

#get exercise info from exercise API
def get_exercise_stats() -> pd.DataFrame:
    #get key info from exercise db api
    if not EXERCISES_CACHE.exists():
        print("Cache not found. Please run fetch_and_cache_exercises() first.")
        return pd.DataFrame(columns=["exercise_id", "exercise_name", "required_equipment", "muscle_group", "targeted_muscles"])

    with EXERCISES_CACHE.open(encoding="utf-8") as f:
        data = json.load(f)

    if isinstance(data, dict):
        data = data.get("data", data.get("exercises", []))
        if isinstance(data, dict):
            data = data.get("exercises", [])

    #loop through JSON file 
    exercise_stats = []
    equipment_names = {
        "body only": "bodyweight", "body weight": "bodyweight", "dumbbell": "dumbbells",
        "kettlebells": "kettlebells", "bands": "resistance_bands",
        "machine": "machines", "exercise ball": "exercise_ball",
    }
    body_parts = {
        "lats": "back", "middle back": "back", "lower back": "back", "traps": "back",
        "quadriceps": "quads", "abdominals": "abs",
    }
    for item in data:
        muscles = item.get("primaryMuscles", [])
        equipment = item.get("equipment")
        exercise_stats.append({
            "exercise_id": item.get("exerciseId") or item.get("id"),
            "exercise_name": item.get("name"),
            "required_equipment": tuple(equipment_names.get(eq, eq) for eq in normalized_values(item.get("equipments", equipment))),
            "muscle_group": normalized_values(item.get("bodyParts", list(dict.fromkeys(body_parts.get(m, m) for m in muscles)))),
            "targeted_muscles": normalized_values(item.get("targetMuscles", muscles)),
            "gif_url": item.get("gifUrl")
        })

    #convert key properties to df
    return pd.DataFrame(exercise_stats, columns=["exercise_id", "exercise_name", "required_equipment", "muscle_group", "targeted_muscles", "gif_url"])

#for exercise w/ weights
@router.post("/weight-adjustment")
async def calculate_weight_adjustment(
    exercise_name: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    current_user_id = current_user.user_id

    user_entries = await get_entries_by_id(current_user_id)

    # Get history for the requested exercise
    exercise_entries = user_entries[
        user_entries["exercise_name"].fillna("").str.strip().str.lower()
        == exercise_name.strip().lower()
    ]

    if exercise_entries.empty:
        return None

    latest_entry = exercise_entries.sort_values("entry_date").iloc[-1]

    current_weight = latest_entry["weight"]
    current_reps = latest_entry["reps"]
    current_sets = latest_entry["sets"]
    current_stress = latest_entry["stress"]
    current_difficulty = latest_entry["difficulty"]

    # Retrieve the user's single target plan
    stmt = select(TargetPlan).where(
        TargetPlan.user_id == current_user_id
    )
    result = await db.execute(stmt)
    current_plan = result.scalar_one_or_none()

    goal_reps = current_plan.reps_goal if current_plan else 0
    goal_sets = current_plan.sets_goal if current_plan else 0

    user_profile_data = await get_user_profile(current_user_id)

    if user_profile_data:
        experience_level = str(
            getattr(user_profile_data.experience_level, "value",
                    user_profile_data.experience_level)
        ).lower()

        primary_goal = str(
            getattr(user_profile_data.primary_goal, "value",
                    user_profile_data.primary_goal)
        ).lower()

        equipment_available = user_profile_data.equipment_available
    else:
        experience_level = "beginner"
        primary_goal = "healthy_lifestyle"
        equipment_available = [
            "bodyweight", "dumbbells", "kettlebells",
            "Resistance Bands", "Barbell"
        ]

    # Set goal-specific rep and set ranges
    if primary_goal in ["endurance", "healthy_lifestyle"]:
        min_reps = 8
        max_reps = 11
        min_sets = 3
        max_sets = 4

    elif primary_goal == "hypertrophy":
        min_reps = 6
        max_reps = 8
        min_sets = 3
        max_sets = 4

    else:
        # Fallback for an unrecognized goal
        min_reps = 8
        max_reps = 11
        min_sets = 3
        max_sets = 4

    # Apply the user's target plan within the goal-specific ranges
    if goal_reps <= 0:
        goal_reps = min_reps

    if goal_sets <= 0:
        goal_sets = min_sets

    effective_goal_reps = max(min_reps, min(goal_reps, max_reps))
    effective_goal_sets = max(min_sets, min(goal_sets, max_sets))

    recommended_weight = current_weight

    if equipment_available:
        if current_stress > 7:
            if experience_level == "beginner":
                recommended_weight = current_weight * 0.9
            elif experience_level in ["intermediate", "advanced"]:
                recommended_weight = current_weight * 0.95

        elif current_reps < effective_goal_reps:
            if experience_level == "beginner":
                recommended_weight = current_weight - 10
            elif experience_level in ["intermediate", "advanced"]:
                recommended_weight = current_weight - 5

        elif current_sets < effective_goal_sets:
            recommended_weight = current_weight

        elif current_reps >= effective_goal_reps and current_sets >= effective_goal_sets:
            if current_difficulty > 8:
                if experience_level == "beginner":
                    recommended_weight = current_weight - 5
                elif experience_level in ["intermediate", "advanced"]:
                    recommended_weight = current_weight - 2
            else:
                if experience_level == "beginner":
                    recommended_weight = current_weight + 2
                elif experience_level in ["intermediate", "advanced"]:
                    recommended_weight = current_weight + 5

    return recommended_weight

#next exercise 
FOCUS_MUSCLES = {
    "upper_body": {"chest", "back", "biceps", "triceps", "shoulders", "forearms", "upper arms", "lower arms", "lats", "traps", "middle back", "lower back"},
    "lower_body": {"quads", "quadriceps", "hamstrings", "glutes", "calves", "adductors", "abductors", "upper legs", "lower legs"},
    "cardio_core": {"abs", "abdominals", "obliques", "waist", "cardio", "cardiovascular system"},
}


def goal_priority(row, goal):
    """Rank catalog movements using explicit goal heuristics; preserve ties."""
    equipment = set(row["required_equipment"])
    name = row["exercise_name"].lower()
    loaded = bool(equipment & {"dumbbells", "barbell", "kettlebells", "machines", "cable", "resistance_bands"})
    conditioning = any(word in name for word in ("run", "jog", "jump", "burpee", "cycling", "rowing"))
    compound = any(word in name for word in ("squat", "deadlift", "press", "pull-up", "push-up", "lunge", "row"))
    if goal == "hypertrophy":
        return 2 * loaded + compound - 2 * conditioning
    if goal == "endurance":
        return 2 * conditioning + ("bodyweight" in equipment)
    return compound + ("bodyweight" in equipment)


@router.get("/exercise-recommendation")
async def exercise_recommendation(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    target_date: Optional[date] = None,
    goal: Optional[GoalEnum] = None,
    focus: Optional[MuscleCategoryEnum] = None,
    muscle_groups: Optional[list[str]] = None,
    equipment: Optional[list[str]] = None
):
    if target_date is None:
        target_date = date.today()

    current_user_id = current_user.user_id
    target_day_name = target_date.strftime("%A").lower()

    # Load exercise catalog
    await fetch_and_cache_exercises()
    exercise_data = get_exercise_stats()

    # Get user profile and equipment
    user_profile = await get_user_profile(current_user_id)

    selected_equipment = (
        equipment
        if equipment is not None
        else (user_profile.equipment_available if user_profile else [])
    )

    user_equipment = normalize_equipment(selected_equipment or [])

    # Determine user's goal
    selected_goal = (
        goal.value
        if goal
        else getattr(user_profile, "primary_goal", "healthy_lifestyle")
    )
    selected_goal = getattr(selected_goal, "value", selected_goal)
    selected_goal = str(selected_goal).lower()

    sets, reps, rest_seconds = {
        "hypertrophy": (3, 8, 120),
        "endurance": (3, 15, 60),
        "healthy_lifestyle": (2, 10, 90),
    }.get(selected_goal, (2, 10, 90))

    def training_exercise(exercise_id, name, details):
        gif_url = details.get("gif_url")

        return {
            "id": exercise_id,
            "name": name,
            "muscle_group": details.get("muscle_group"),
            "target_muscle": details.get("targeted_muscles", ()),
            "equipment": details.get("required_equipment", ()),
            "gif_url": gif_url if pd.notna(gif_url) else None,
            "sets": sets,
            "reps": reps,
            "rest_seconds": rest_seconds,
        }

    # Check for exercises saved in the user's planner
    saved_result = await db.execute(
        select(
            PlannedExercise.exercise_id,
            PlannedExercise.exercise_name
        )
        .where(
            PlannedExercise.user_id == current_user_id,
            PlannedExercise.day == target_day_name
        )
        .order_by(
            PlannedExercise.exercise_name,
            PlannedExercise.exercise_id
        )
    )

    saved_exercises = saved_result.all()

    if saved_exercises:
        catalog = exercise_data.drop_duplicates("exercise_id").set_index("exercise_id")
        details_by_id = catalog.to_dict(orient="index")

        return {
            "day": target_day_name,
            "source": "planner",
            "muscle_groups": muscle_groups or [],
            "equipment_available": user_equipment,
            "recommendations": [
                training_exercise(
                    exercise_id,
                    name,
                    details_by_id.get(exercise_id, {})
                )
                for exercise_id, name in saved_exercises
            ],
        }

    # No equipment means no automatic recommendations
    if not selected_equipment:
        return {
            "day": target_day_name,
            "muscle_groups": [],
            "recommendations": [],
            "equipment_available": []
        }

    # Get rejected exercises
    rejected_exercises = await get_rejected_exercises(
        current_user_id,
        target_date
    )
    rejected_exercise_ids = set(rejected_exercises["exercise_id"])

    # Normalize catalog equipment
    exercise_data["normalized_equipment"] = (
        exercise_data["required_equipment"].apply(normalize_equipment)
    )

    # Filter by available equipment and rejected exercises
    available_exercises = exercise_data[
        exercise_data["normalized_equipment"].apply(
            lambda required: all(
                eq == "bodyweight" or eq in user_equipment
                for eq in required
            )
        )
        & ~exercise_data["exercise_id"].isin(rejected_exercise_ids)
    ]

    print("Profile equipment:", selected_equipment)
    print("Normalized user equipment:", user_equipment)
    print("Total exercises:", len(exercise_data))
    print("After equipment/rejected filter:", len(available_exercises))

    # Map frontend muscle-group enum values to exercise catalog categories
    MUSCLE_GROUP_MAPPING = {
        "biceps": "upper arms",
        "triceps": "upper arms",
        "quads": "upper legs",
        "hamstrings": "upper legs",
        "glutes": "upper legs",
        "calves": "lower legs",
        "abs": "waist",
    }

    # Determine today's muscle groups
    fitness_profile = await get_fitness_profile(current_user, db)

    if muscle_groups:
        selected_groups = normalized_values(muscle_groups)

    elif fitness_profile and fitness_profile.weekly_split:
        weekly_split = {
            day.lower(): groups
            for day, groups in fitness_profile.weekly_split.items()
        }
        selected_groups = normalized_values(
            weekly_split.get(target_day_name, [])
        )

    else:
        selected_groups = []

    today_muscle_groups = {
        MUSCLE_GROUP_MAPPING.get(group, group)
        for group in selected_groups
    }

    # Filter exercises by focus or selected muscle groups
    print("\n--- MUSCLE GROUP DEBUG ---")
    print("Target day:", target_day_name)
    print("Saved weekly split:", fitness_profile.weekly_split if fitness_profile else None)
    print("Selected muscle groups:", today_muscle_groups)

    print("Catalog muscle groups:")
    print(
        available_exercises["muscle_group"]
        .explode()
        .dropna()
        .unique()
    )

    print("--- END DEBUG ---\n")
    if focus:
        focus_muscles = FOCUS_MUSCLES[focus.value]

        available_exercises = available_exercises[
            available_exercises.apply(
                lambda row: bool(
                    focus_muscles.intersection(
                        (*row["muscle_group"], *row["targeted_muscles"])
                    )
                ),
                axis=1
            )
        ]

    elif today_muscle_groups:
        available_exercises = available_exercises[
            available_exercises["muscle_group"].apply(
                lambda groups: any(
                    group in today_muscle_groups
                    for group in groups
                )
            )
        ]

    # Retrieve workout history
    user_entries = await get_entries_by_id(current_user_id)

    # Track muscles already worked
    targeted_muscles_worked_out = set()

    if not user_entries.empty:
        user_entries["entry_date"] = (
            pd.to_datetime(user_entries["entry_date"]).dt.date
        )

        # Avoid repeating muscles already trained on the target date
        today_entries = user_entries[
            user_entries["entry_date"] == target_date
        ]

        for _, entry in today_entries.iterrows():
            matched_exercise = exercise_data[
                exercise_data["exercise_name"] == entry.get("exercise_name")
            ]

            if not matched_exercise.empty:
                targeted_muscles_worked_out.update(
                    matched_exercise.iloc[0]["targeted_muscles"]
                )

        # Enforce the 48-hour recovery buffer
        latest_entry = user_entries.sort_values("entry_date").iloc[-1]
        latest_date = latest_entry["entry_date"]

        days_since_workout = (target_date - latest_date).days

        if 0 <= days_since_workout < 2:
            recent_exercise = exercise_data[
                exercise_data["exercise_name"]
                == latest_entry.get("exercise_name")
            ]

            recent_groups = set(
                group
                for groups in recent_exercise["muscle_group"]
                for group in groups
            )

            recent_matches = exercise_data[
                exercise_data["muscle_group"].apply(
                    lambda groups: bool(recent_groups.intersection(groups))
                )
            ]

            for _, row in recent_matches.iterrows():
                targeted_muscles_worked_out.update(
                    row["targeted_muscles"]
                )

    # Rank available exercises by the user's goal
    ranked_exercises = sorted(
        (row for _, row in available_exercises.iterrows()),
        key=lambda row: goal_priority(row, selected_goal),
        reverse=True
    )

    print("Exercises available for ranking:", len(ranked_exercises))
    print("Muscles already worked out:", targeted_muscles_worked_out)

    # Select recommendations
    recommended_exercises = []
    muscle_group_counts = {}

    max_per_muscle_group = 3
    total_target_exercises = 5

    for row in ranked_exercises:
        muscle_group = row["muscle_group"]
        target_muscles = row["targeted_muscles"]
        exercise_name = row["exercise_name"]
        exercise_id = row["exercise_id"]

        # Use a tuple as the dictionary key in case muscle_group is a list
        group_key = tuple(muscle_group) if isinstance(
            muscle_group, (list, tuple, set)
        ) else muscle_group

        if group_key not in muscle_group_counts:
            muscle_group_counts[group_key] = 0

        # Avoid repeating already-targeted muscles
        if not targeted_muscles_worked_out.isdisjoint(target_muscles):
            print(f"SKIPPED {exercise_name}: target muscle already selected")
            continue

        # Limit exercises per muscle group
        if muscle_group_counts[group_key] >= max_per_muscle_group:
            print(f"SKIPPED {exercise_name}: muscle group limit reached")
            continue

        targeted_muscles_worked_out.update(target_muscles)
        muscle_group_counts[group_key] += 1

        recommended_exercises.append(
            training_exercise(exercise_id, exercise_name, row)
        )

        print(f"RECOMMENDED: {exercise_name}")

        if len(recommended_exercises) >= total_target_exercises:
            break

    return {
        "day": target_day_name,
        "muscle_groups": today_muscle_groups,
        "equipment_available": user_equipment,
        "recommendations": recommended_exercises
    }

async def test_exercise_recommendation():
    async with async_session_maker() as session:
        result = await session.execute(text("""
            SELECT
                current_database(),
                current_schema(),
                current_setting('search_path')
        """))
        print("PYTHON DATABASE:", result.fetchone())

        result = await session.execute(text("""
            SELECT column_name
            FROM information_schema.columns
            WHERE table_name = 'user_profiles'
            AND column_name = 'weekly_split'
        """))
        print("PYTHON WEEKLY SPLIT COLUMN:", result.fetchall())

    test_user_id = uuid.UUID("2aee0c5a-b1e7-42d1-b31b-17b3c4e2be68")

    async with async_session_maker() as db:

        # 1. Correct the user's existing goal in the database
        await db.execute(
            text("""
                UPDATE user_profiles
                SET primary_goal = 'HYPERTROPHY'
                WHERE user_id = :user_id
            """),
            {"user_id": test_user_id}
        )
        await db.commit()

        # 2. Verify the goal update
        result = await db.execute(
            text("""
                SELECT user_id, primary_goal
                FROM user_profiles
                WHERE user_id = :user_id
            """),
            {"user_id": test_user_id}
        )

        print("USERS FROM PYTHON:", result.mappings().all())

        # 3. Load both user profiles
        result = await db.execute(
            select(User)
            .options(
                selectinload(User.profile).load_only(
                    UserProfile.user_id,
                    UserProfile.primary_goal,
                    UserProfile.experience_level,
                    UserProfile.equipment_available,
                    UserProfile.is_onboarded,
                    UserProfile.session_duration,
                    UserProfile.preferred_workout_days,
                ),
                selectinload(User.fitness_profile)
            )
            .where(User.user_id == test_user_id)
        )

        current_user = result.scalar_one_or_none()

        if current_user is None:
            print("No users found.")
            return

        # 4. Retrieve both profiles
        user_profile = current_user.profile
        fitness_profile = current_user.fitness_profile

        if user_profile is None:
            print("No user profile found.")
            return

        if fitness_profile is None:
            print("No fitness profile found.")
            return

        # 5. Set the test weekly split
        test_weekly_split = {
            "Monday": ["chest", "shoulders"],
            "Wednesday": ["back", "upper arms"],
            "Friday": ["upper legs", "lower legs"]
        }

        fitness_profile.weekly_split = test_weekly_split
        await db.commit()

        print("Profile equipment:", user_profile.equipment_available)
        print("Saved weekly split:", fitness_profile.weekly_split)

        # 6. Run the actual exercise recommendation function
        recommendations = await exercise_recommendation(
            current_user=current_user,
            db=db,
            target_date=date(2026, 12, 2),
            equipment=None
        )

        # 7. Display recommendation results
        print("\nNormalized equipment:", recommendations["equipment_available"])
        print("Selected day:", recommendations["day"])
        print("Selected muscle groups:", recommendations["muscle_groups"])

        print("\nRecommendations:")

        for exercise in recommendations["recommendations"]:
            print(
                exercise["name"],
                "| Equipment:", exercise["equipment"],
                "| Target muscle:", exercise["target_muscle"]
            )

@router.post("/removed-exercise")
async def save_removed_exercise(request: RejectedExerciseCreate, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db), target_date: Optional[date] = None):
    current_user_id = current_user.user_id
    
    #get exercise id + date from frotntend
    rejected_exercise_id = request.exercise_id 
    rejectDate = request.rejection_date 

    #create entry for rejected exercise
    rejected_exercise = RejectedExercise(
        user_id = current_user_id,
        exercise_id = rejected_exercise_id,
        rejection_date = rejectDate
    )

    #store in database
    stmt = (select(RejectedExercise.user_id, RejectedExercise.exercise_id, RejectedExercise.rejection_date, RejectedExercise.rejection_id)
    .where(RejectedExercise.user_id == current_user_id, RejectedExercise.exercise_id == rejected_exercise_id, RejectedExercise.rejection_date == rejectDate)
    )

    result = await db.execute(stmt)

    #check if exists 
    existing_rejection = result.scalar_one_or_none()

    #check if it texists
    if existing_rejection:
        return {"message": "Exercise already in rejected exercises list"}
    else:
        db.add(rejected_exercise)
        await db.commit()  
        return {"message": "Exercises succesffuly rejected"} 

async def test_predict_workout():
    # 1. Inspect the database table columns
    async with async_session_maker() as db:
        result = await db.execute(text("""
            SELECT
                table_catalog,
                table_schema,
                table_name,
                column_name,
                data_type
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'user_profiles'
            ORDER BY ordinal_position
        """))

        print("PYTHON USER_PROFILES COLUMNS:")
        for row in result.fetchall():
            print(row)

        result = await db.execute(text("""
            SELECT
                current_database(),
                current_schema(),
                inet_server_addr(),
                inet_server_port(),
                current_setting('search_path')
        """))

        print("PYTHON DATABASE:", result.fetchone())
    
    async with async_session_maker() as db:
        result = await db.execute(text("""
            SELECT
                current_database(),
                current_schema(),
                inet_server_addr(),
                inet_server_port(),
                version()
        """))

    print("PYTHON CONNECTION:", result.fetchone())
    
    from .routes.AnalyticsRoute import predict_workout
    async with async_session_maker() as db:
        result = await db.execute(text("""
        SELECT
            current_database(),
            current_schema(),
            current_setting('search_path')
        """))
        print("PYTHON DATABASE:", result.fetchone())

        result = await db.execute(text("""
            SELECT table_schema, table_name, column_name
            FROM information_schema.columns
            WHERE table_name = 'user_profiles'
            AND column_name = 'weekly_split'
        """))
        print("PYTHON WEEKLY SPLIT COLUMN:", result.fetchall())

    test_user_id = uuid.UUID("2aee0c5a-b1e7-42d1-b31b-17b3c4e2be68")

    async with async_session_maker() as db:

        # 1. Load the test user and both profiles
        result = await db.execute(
            select(User)
            .options(
                selectinload(User.profile),
                selectinload(User.fitness_profile)
            )
            .where(User.user_id == test_user_id)
        )

        current_user = result.scalar_one_or_none()

        if current_user is None:
            print("No users found.")
            return

        if current_user.profile is None:
            print("No user profile found.")
            return

        if current_user.fitness_profile is None:
            print("No fitness profile found.")
            return

        # 2. Set the test weekly split
        test_weekly_split = {
            "Monday": ["chest", "shoulders"],
            "Wednesday": ["back", "upper arms"],
            "Friday": ["upper legs", "lower legs"]
        }

        current_user.fitness_profile.weekly_split = test_weekly_split
        await db.commit()

        print("Profile equipment:", current_user.profile.equipment_available)
        print("Saved weekly split:", current_user.fitness_profile.weekly_split)

        # 3. Run the complete workout prediction
        workout = await predict_workout(
            current_user=current_user,
            db=db,
            target_date=date(2026, 12, 2), 
            muscle_groups = [MuscleGroupEnum.BACK, MuscleGroupEnum.BICEPS]
        )

        # 4. Display the predicted workout
        print("\nPredicted Workout")
        print("Day:", workout["day"])
        print("Date:", workout["date"])

        print("\nWorkout Plan:")

        for exercise_name, details in workout["workout_plan"].items():
            print(
                "\nExercise:", exercise_name,
                "| Muscle group:", details.get("muscle_group"),
                "| Target muscle:", details.get("target_muscle"),
                "| Equipment:", details.get("equipment"),
                "| Recommended weight:", details.get("recommended_weight"),
                "| GIF:", details.get("gif_url")
            )

def main():
    asyncio.run(test_predict_workout())

if __name__ == "__main__":
    main()
