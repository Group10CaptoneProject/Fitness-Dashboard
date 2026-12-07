from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import date
from typing import Optional

from ..db import get_db, User, MuscleCategoryEnum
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
    focus: Optional[MuscleCategoryEnum] = None
):
    # Use today's date if none is provided
    if target_date is None:
        target_date = date.today()

    # Get exercise recommendations for the selected date and focus
    recommendation_list = await exercise_recommendation(
        current_user=current_user,
        db=db,
        target_date=target_date,
        focus=focus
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