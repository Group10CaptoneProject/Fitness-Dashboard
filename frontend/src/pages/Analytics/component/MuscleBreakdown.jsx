import { useEffect, useState } from "react";
import useMediaQuery from "@mui/material/useMediaQuery";
import { PieChart } from "@mui/x-charts/PieChart";
import styles from "../Analytics.module.css";

const API_URL = (process.env.REACT_APP_API_URL || "http://localhost:8888").replace(/\/+$/, "");
const categories = [
    { id: "upper_body", label: "Upper body", color: "#2563eb" },
    { id: "lower_body", label: "Lower body", color: "#0d9488" },
    { id: "core", label: "Core", color: "#9333ea" },
];
const durationFormat = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 });

export default function MuscleBreakdown() {
    const isMobile = useMediaQuery("(max-width: 600px)");
    const [entries, setEntries] = useState(null);
    const [error, setError] = useState("");

    useEffect(() => {
        const controller = new AbortController();

        async function loadEntries() {
            try {
                const token = localStorage.getItem("access_token");
                if (!token) throw new Error("Sign in to see your workout breakdown.");

                const response = await fetch(`${API_URL}/entries/`, {
                    headers: { Authorization: `Bearer ${token}` },
                    signal: controller.signal,
                });
                if (!response.ok) throw new Error("Could not load your workout breakdown.");
                const data = await response.json();
                if (!controller.signal.aborted) setEntries(data);
            } catch (error) {
                if (!controller.signal.aborted) setError(error.message);
            }
        }

        loadEntries();
        return () => controller.abort();
    }, []);

    const counts = { upper_body: 0, lower_body: 0, core: 0 };
    const durationByDay = new Map();
    for (const { entry_date, duration, muscle_category } of entries ?? []) {
        if (entry_date && Number.isFinite(duration) && duration >= 0) {
            durationByDay.set(entry_date, (durationByDay.get(entry_date) ?? 0) + duration);
        }

        if (muscle_category === "upper_body" || muscle_category === "lower_body") {
            counts[muscle_category] += 1;
        } else if (muscle_category === "cardio_core") {
            counts.core += 1;
        }
    }

    const data = categories.map(category => ({ ...category, value: counts[category.id] }));
    const total = data.reduce((sum, { value }) => sum + value, 0);
    const percentage = value => `${(value / total * 100).toFixed(1)}%`;
    const dailyDurations = [...durationByDay.values()];
    const workoutDays = dailyDurations.length;
    const averageDuration = workoutDays
        ? dailyDurations.reduce((sum, duration) => sum + duration, 0) / workoutDays
        : null;

    return (
        <section className={styles.muscleBreakdown} aria-labelledby="muscle-breakdown-title">
            <h2 id="muscle-breakdown-title">Workout Breakdown</h2>
            <p>Share of all logged workouts by area.</p>
            {error && <p role="alert">{error}</p>}
            {!entries && !error && <p role="status">Loading workout breakdown…</p>}
            {entries && total === 0 && <p>Log a workout to see your breakdown.</p>}
            {entries && (
                <div className={styles.workoutOverview}>
                    {total > 0 && (
                        <div className={styles.breakdownContent}>
                            {!isMobile && (
                                <PieChart
                                    height={240}
                                    hideLegend
                                    series={[{
                                        data: data.filter(({ value }) => value > 0),
                                        valueFormatter: ({ value }) => percentage(value),
                                    }]}
                                />
                            )}
                            <ul className={styles.breakdownLegend}>
                                {data.map(({ id, label, color, value }) => (
                                    <li key={id}>
                                        <span className={styles.breakdownSwatch} style={{ backgroundColor: color }} />
                                        <span>{label}</span>
                                        <strong>{percentage(value)}</strong>
                                    </li>
                                ))}
                            </ul>
                        </div>
                    )}
                    <div className={styles.averageDuration}>
                        <h3>Average Workout Duration</h3>
                        {averageDuration === null ? (
                            <p>No workout durations logged yet.</p>
                        ) : (
                            <>
                                <p className={styles.durationValue}>{durationFormat.format(averageDuration)} min</p>
                                <p>Across {workoutDays} logged workout {workoutDays === 1 ? "day" : "days"}</p>
                            </>
                        )}
                    </div>
                </div>
            )}
        </section>
    );
}
