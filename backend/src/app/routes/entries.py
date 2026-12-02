import uuid
import pandas as pd
from datetime import date
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete

from ..db import get_db, DailyEntry, DailyScore, User
from ..schema import DailyEntryCreate
from ..analytics import calculate_readiness_data, update_user_dashboard  # or your scoring function
from ..security import get_current_user
router = APIRouter(prefix="/entries", tags=["Daily Entries"])

#NaN and infinity cannot be sent as JSON (the response crashes with a 500), so replace them with null
def json_safe_records(dataframe):
    cleaned = dataframe.replace([float("inf"), float("-inf")], float("nan"))
    cleaned = cleaned.astype(object).where(cleaned.notna(), None)
    return cleaned.to_dict(orient="records")

# Create a new daily entry.
@router.post("/")
async def create_daily_entry(
    entry_data: DailyEntryCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    current_user_id = current_user.user_id

    # Always use the logged-in user's ID.
    entry_values = {
        **entry_data.model_dump(),
        "user_id": current_user_id
    }

    # Always create a NEW record.
    # Multiple exercises (including repeated exercises) can be logged on the same date.
    new_entry = DailyEntry(**entry_values)
    db.add(new_entry)

    await db.commit()
    await db.refresh(new_entry)

    # Query past entries for analytics (ending on the date being calculated).
    # NOTE: This currently limits to 7 ENTRY ROWS, not 7 distinct calendar days.
    # We will address daily grouping in Step 3.
    result = await db.execute(
        select(DailyEntry)
        .where(
            DailyEntry.user_id == current_user_id,
            DailyEntry.entry_date <= new_entry.entry_date
        )
        .order_by(
            DailyEntry.entry_date.desc(),
            DailyEntry.entry_id.asc()
        )
        .limit(7)
    )

    user_entries = result.scalars().all()

    # Convert SQL table entry objects into a DataFrame.
    entries_table = [
        {
            "entry_date": entry.entry_date,
            "sleep": entry.sleep,
            "energy_level": entry.energy_level,
            "soreness": entry.soreness,
            "stress": entry.stress,
            "heart_rate": entry.heart_rate,
            "duration": entry.duration,
            "difficulty": entry.difficulty,
            "sets": entry.sets,
            "reps": entry.reps,
            "weight": entry.weight,
            "muscle_category": (
                entry.muscle_category.value
                if hasattr(entry.muscle_category, "value")
                else entry.muscle_category
            ),
            "muscle_group": (
                entry.muscle_group.value
                if hasattr(entry.muscle_group, "value")
                else entry.muscle_group
            ),
            "exercise_name": entry.exercise_name,
        }
        for entry in user_entries
    ]

    entry_df = pd.DataFrame(entries_table)

    # Calculate readiness data.
    readiness_results = await calculate_readiness_data(entry_df)

    # Remove the existing score for this date so it can be recalculated.
    await db.execute(
        delete(DailyScore).where(
            DailyScore.user_id == current_user_id,
            DailyScore.score_date == new_entry.entry_date
        )
    )
    await db.commit()

    # Update the user's dashboard.
    await update_user_dashboard(
        user_id=current_user_id,
        score_date=new_entry.entry_date,
        dashboard=readiness_results
    )

    return {
        "message": "Daily entry saved",
        "entry": new_entry,
        "readiness": json_safe_records(readiness_results)
    }


# Get ALL saved entries for one date.
# Used to refill the daily entry page.
@router.get("/by-date/{entry_date}")
async def get_daily_entries_by_date(
    entry_date: date,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        select(DailyEntry)
        .where(
            DailyEntry.user_id == current_user.user_id,
            DailyEntry.entry_date == entry_date
        )
        .order_by(DailyEntry.entry_id.asc())
    )

    entries = result.scalars().all()

    # Return an empty list if no entries exist for that date.
    return [
        {
            "entry_id": entry.entry_id,
            "user_id": str(entry.user_id),
            "entry_date": entry.entry_date.isoformat(),
            "sleep": entry.sleep,
            "energy_level": entry.energy_level,
            "soreness": entry.soreness,
            "stress": entry.stress,
            "heart_rate": entry.heart_rate,
            "duration": entry.duration,
            "difficulty": entry.difficulty,
            "sets": entry.sets,
            "reps": entry.reps,
            "weight": entry.weight,
            "muscle_category": (
                entry.muscle_category.value
                if hasattr(entry.muscle_category, "value")
                else entry.muscle_category
            ),
            "muscle_group": (
                entry.muscle_group.value
                if hasattr(entry.muscle_group, "value")
                else entry.muscle_group
            ),
            "exercise_name": entry.exercise_name,
        }
        for entry in entries
    ]


# Get all saved entries for the logged-in user.
@router.get("/")
async def get_daily_entries(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        select(DailyEntry)
        .where(DailyEntry.user_id == current_user.user_id)
        .order_by(
            DailyEntry.entry_date.desc(),
            DailyEntry.entry_id.asc()
        )
    )

    entries = result.scalars().all()

    return [
        {
            "entry_id": entry.entry_id,
            "user_id": str(entry.user_id),
            "entry_date": entry.entry_date.isoformat(),
            "sleep": entry.sleep,
            "energy_level": entry.energy_level,
            "soreness": entry.soreness,
            "stress": entry.stress,
            "heart_rate": entry.heart_rate,
            "duration": entry.duration,
            "difficulty": entry.difficulty,
            "sets": entry.sets,
            "reps": entry.reps,
            "weight": entry.weight,
            "muscle_category": (
                entry.muscle_category.value
                if hasattr(entry.muscle_category, "value")
                else entry.muscle_category
            ),
            "muscle_group": (
                entry.muscle_group.value
                if hasattr(entry.muscle_group, "value")
                else entry.muscle_group
            ),
            "exercise_name": entry.exercise_name,
        }
        for entry in entries
    ]
