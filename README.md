# Personal-Health-Analytics-Forecasting

A planned local-first web app for exploring personal health trends and testing how well they predict future measurements.

**Project status** — Design stage. This repository currently contains the project overview and roadmap. There is no runnable application, demo dataset, or device integration yet.

## What the app will help you answer

- How do my recent activity, sleep, and body measurements compare with my usual range?
- Which changes have persisted over weeks or months?
- If my current habits continue, where might my measurements be in 7, 30, 90, or 180 days?
- How might those projections change under a different activity, sleep, or nutrition routine?

The central feature is a forecast you can check later. For example, you could save a 30-day body weight forecast today, then return in a month to see the original prediction alongside your actual measurements. The dashboard would show how far the forecast missed and whether it improved on a simple rolling average.

## First release

The first milestone is a single-user dashboard that runs on a personal computer. A reproducible demo with clearly labeled synthetic data will let users explore the full forecasting workflow without connecting a device or providing API credentials.

| Workflow | Planned experience |
| --- | --- |
| Record and import | Add or edit body measurements and import historical observations from CSV. |
| Explore trends | Review activity, sleep, and body measurements over time. Compare raw observations with rolling averages and identify gaps in the data. |
| Forecast | Start with body weight trends. Show the forecast horizon, assumptions, and limitations, or explain which observations are missing. |
| Review accuracy | Compare saved forecasts with later observations and inspect errors by forecast horizon. |

## How forecasts will be evaluated

1. **Start with simple baselines.** Compare the last observed value, rolling averages, and exponential smoothing. Adopt more complex models only when they improve performance on unseen observations.
2. **Test in chronological order.** Move the forecast date forward through historical data. At each date, use only information available at that time.
3. **Preserve each prediction.** Save the model version, data cutoff, assumptions, and predicted values so later model updates cannot rewrite earlier results.
4. **Report accuracy by horizon.** Show mean absolute error, root mean squared error, and signed error to reveal systematic overprediction or underprediction. Where prediction intervals are supported, report how often observations fall inside them.

Activity and sleep duration are the next forecasting targets. Body composition forecasts will require suitable measurements and validated models. When evidence is insufficient, the dashboard will explain the gap and withhold the estimate.

## Planned data sources and privacy

- **Wearables** — Explore Fitbit synchronization through the Google Health API and OAuth, subject to device support and authorized access. CSV and JSON imports will provide alternatives.
- **Body measurements** — Support manual entry and investigate Huawei CH18 scale exports and Apple Health imports.
- **Nutrition** — Let users review food and portion estimates from meal photos before calculating nutrients from a nutrition database.

The design keeps personal records in a local PostgreSQL database and separates them from demo data. External services, including cloud-based photo analysis, may require sending data off the device. The app should explain what would be shared before a user enables those features. Keep personal exports, photos, and credentials out of version control.

## Proposed architecture

The application will use a modular monolith with separate components for ingestion, analysis, forecasting, and the web interface.

```mermaid
flowchart TD
    Sources[Manual entries, files, and device APIs] --> Raw[Raw observations in PostgreSQL]
    Raw --> Transform[Validation and transformation with Python and dbt]
    Transform --> History[Analysis-ready history]
    History --> Models[Forecasting and evaluation]
    Models --> Results[Saved forecasts and accuracy metrics]
    History --> API[FastAPI]
    Results --> API
    API --> UI[React dashboard]
```

| Area | Proposed tools |
| --- | --- |
| Web interface | React, TypeScript, Vite, Tailwind CSS, Apache ECharts |
| API and storage | Python, FastAPI, Pydantic, SQLAlchemy, Alembic, PostgreSQL |
| Data pipelines and modeling | dbt Core, pandas, NumPy, statsmodels, scikit-learn |
| Development and testing | Docker Compose, GitHub Actions, pytest, Vitest, Playwright |

## Roadmap

| Phase | Milestone |
| --- | --- |
| 0 | Set up the local environment, database migrations, API, frontend, and continuous integration. |
| 1 | Build the dashboard, measurement editor, CSV import, and synthetic demo. |
| 2 | Add baseline forecasts, saved predictions, and historical evaluation. |
| 3 | Verify device integrations and support historical imports and incremental synchronization. |
| 4 | Add meal logging, photo-assisted food recognition, and nutrient estimates. |
| 5 | Compare hypothetical routines and evaluate personalized models against the baselines. |
| 6 | Improve mobile usability, accessibility, privacy, backup, and restore. |

## Interpretation and limits

The platform is intended for personal tracking and exploration. Forecasts describe possible outcomes under stated assumptions. A relationship observed in historical data alone cannot establish what will happen after a change in behavior. Scenario comparisons will show numerical effects only when a model supports that use. The app is not intended for medical diagnosis or treatment.
