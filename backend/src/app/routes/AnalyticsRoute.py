from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import date, timedelta
from typing import Optional

from ..db import get_db, User, UserFitnessProfile, MuscleGroupEnum
from ..security import get_current_user # using your teammate's security!
from ..RandomForestClassifier import calculate_weight_adjustment, exercise_recommendation
from .profile import get_fitness_profile, get_or_create_user_profile

router = APIRouter(prefix="/analytics", tags=["Analytics & Prediction"])

#random forest model -> fast API route. accept metrics to return live model predictions  
@router.post("/predict")
async def predict_workout(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    target_date: Optional[date] = None,
    muscle_groups: Optional[list[MuscleGroupEnum]] = None
):
    # Use today's date if none is provided
    if target_date is None:
        target_date = date.today()

    # Convert enum members into their string values for exercise_recommendation
    selected_muscle_groups = (
        [group.value for group in muscle_groups]
        if muscle_groups is not None
        else None
    )
    
    # Get exercise recommendations for the selected date and focus
    recommendation_list = await exercise_recommendation(
        current_user=current_user,
        db=db,
        target_date=target_date,
        muscle_groups = selected_muscle_groups
    )

    exercise_list = recommendation_list.get("recommendations", [])
    target_day = recommendation_list.get("day", "")

    prediction_record = {}

    for exercise in exercise_list:
        name = exercise["name"]

        recommended_weight = await calculate_weight_adjustment(
            exercise_name=name,
            current_user=current_user,
            db=db
        )

        prediction_record[name] = {
            "muscle_group": exercise.get("muscle_group"),
            "target_muscle": exercise.get("target_muscle"),
            "equipment": exercise.get("equipment"),
            "recommended_weight": recommended_weight,
            "gif_url": exercise.get("gif_url")
        }

    return {
        "day": target_day,
        "date": target_date,
        "workout_plan": prediction_record
    }

@router.post("/predict/weekWorkout")
async def generate_weekly_workout(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    # Get current user and fitness profile
    current_user_id = current_user.user_id

    result = await db.execute(
        select(UserFitnessProfile).where(
            UserFitnessProfile.user_id == current_user_id
        )
    )
    current_fitness_profile = result.scalar_one_or_none()

    # Check that fitness profile exists
    if current_fitness_profile is None:
        raise HTTPException(
            status_code=404,
            detail="Fitness profile not found"
        )

    workout_days = current_fitness_profile.preferred_workout_days or []
    user_split = current_fitness_profile.weekly_split or {}

    weekly_workout_routine = []

    today = date.today()

    day_numbers = {
        "monday": 0,
        "tuesday": 1,
        "wednesday": 2,
        "thursday": 3,
        "friday": 4,
        "saturday": 5,
        "sunday": 6
    }

    for day in workout_days:
        day_name = day.lower()

        # Check that the workout day is valid
        if day_name not in day_numbers:
            continue

        # Get the muscle groups assigned to this day
        muscle_groups = user_split.get(day_name, [])

        # Calculate the next occurrence of this workout day
        days_ahead = (day_numbers[day_name] - today.weekday()) % 7
        target_date = today + timedelta(days=days_ahead)

        # Generate the workout for this date
        current_workout = await predict_workout(
            muscle_groups=muscle_groups,
            current_user=current_user,
            db=db,
            target_date=target_date
        )

        weekly_workout_routine.append(current_workout)

    return weekly_workout_routine