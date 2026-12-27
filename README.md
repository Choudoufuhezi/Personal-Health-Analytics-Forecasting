# Trajectory

## Project Intention

I have been struggling with obesity for quite some time. Over the years, I have made several attempts to lose weight. What I have found hardest is sustaining the changes in my behaviour long enough to reach my goals.

What fascinates and frustrates me most is the gap between what I understand about the consequences of my behaviour and the decisions I actually make.

There have been countless times when I craved food even though I felt little or no physical hunger. I imagined how satisfying it would be to eat and how much more relaxed I would feel afterwards. The experience rarely lived up to that expectation. Sometimes I ended up physically uncomfortable and slept poorly. Yet the next time I had a craving, I found myself looking forward to that same feeling of satisfaction.

With my academic background in psychology and data science, I became increasingly curious about that gap. What kind of feedback actually changes the decisions I make in the moment?

One thing I have noticed about myself is how strongly I respond to numbers. I see this most clearly in the way I manage my money. When I can see where I stand financially, track my spending, and project where I am headed if I keep spending at the same rate, it changes what I choose to buy today.

I started wondering whether seeing a similar projection of my own health might change the choices I make about food and activity.

### My Hypothesis

The immediate rewards associated with certain behaviours are often tangible and readily accessible, while their long-term consequences can feel abstract and distant.

**My hypothesis is that making the potential long-term consequences of present behaviours more visible, quantifiable, and personally relevant may help individuals make more informed and sustainable decisions.**

I already know that my habits can affect my long-term health. Would it feel different to see how my own health indicators might change over the next three, six, or twelve months? I imagine looking at a projection based on my own history and being able to see how much uncertainty surrounds it.

I want to find out whether bringing those possible futures a little closer can influence the decisions I make each day.

### Why Trajectory?

Trajectory is my attempt to investigate this hypothesis through behavioural psychology, data engineering, statistical modelling, and software development.

I will be the first participant in this ongoing personal experiment. I want to keep asking two questions as I use Trajectory. How well did the forecasts match what actually happened? And did seeing them change anything about the choices I made?

I also recognise that obesity is a complex condition shaped by biological, psychological, environmental, and socioeconomic factors. Quantitative feedback may help some people while creating anxiety or encouraging unhealthy patterns of behaviour in others. I intend to take that risk seriously throughout the development of this project.

I hope that what begins as an attempt to understand and address my own struggles can eventually become something useful to others who share similar experiences.

**I do not know whether my hypothesis will hold. That is precisely why I am building this project.**

## Project Overview

I am designing Trajectory as a local-first web app for exploring personal health trends, saving forecasts, and comparing them with later measurements.

**Project status** - v0.0.4 adds a [React dashboard](docs/development/DASHBOARD.md) for weight, nutrition, energy balance, physical activity, sleep and data coverage. The dashboard reads FastAPI and dbt views over separate demo and personal PostgreSQL databases. Manual measurements, body CSV imports and [daily nutrition](docs/api/NUTRITION.md) are available through the API. [Google sign-in](docs/integrations/GOOGLE_LOGIN.md) protects Personal records. After Google Health consent, use **Sync Fitbit** in Personal to import daily activity, sleep and weight readings. The [missing data policy](docs/analytics/IMPUTATION.md) separates measured values from candidate forecast inputs. The internal [naive forecast](docs/analytics/FORECASTING.md#naive-forecast) uses the last measured daily weight median within seven completed days. Open **Trajectory** in Demo or signed-in Personal mode for [OLS and Ridge projections](docs/analytics/REGRESSION.md), absolute weight, change and percentage views. Personal previews report how many eligible training pairs each horizon still needs. Saved forecasts remain planned.

### Run the backend

With Docker Compose and Python installed, run these commands from the repository root.

```sh
python scripts/setup.py
docker compose up -d --build --wait
```

Demo works without Google. For Personal, complete [local Google setup](docs/integrations/GOOGLE_LOGIN.md).

Open the [dashboard](http://127.0.0.1:5173) to explore the fictional demo year. Open [Swagger UI](http://127.0.0.1:8000/docs) or check [database status](http://127.0.0.1:8000/api/v1/status). The setup script creates local credentials once. Keep `.env` private. Run `docker compose down` to stop the containers and retain the database volume.

Explore the [analytics guide and data lineage](docs/analytics/ANALYTICS.md) or [check demo coverage](http://127.0.0.1:8000/api/v1/analytics/quality). Views update automatically after committed edits. Weight trends require the measured method.

Try the [body measurement and CSV examples](docs/api/BODY_MEASUREMENTS.md) or [browse the latest demo measurements](http://127.0.0.1:8000/api/v1/body-measurements?dataset=demo&limit=5). Deleting an observation hides it from current results and retains its revision history.

See [local setup and tests](docs/development/SETUP.md), [API contracts](docs/api/API_CONTRACTS.md) and [development progress](docs/development/PROGRESS.md).

### Questions Trajectory Will Help Explore

- How do my recent activity, sleep, and body measurements compare with my usual range?
- Which changes have persisted over weeks or months?
- If my current habits continue, where might my measurements be in 7, 30, 90, or 180 days?
- How might those projections change under a different activity, sleep, or nutrition routine?

The central feature is a forecast you can check later. For example, you could save a 30-day body weight forecast today, then return in a month to see the original prediction alongside your actual measurements. The dashboard would show how far the forecast missed and whether it improved on a simple rolling average.

## Planned dashboard release · v0.1.0

The first milestone is a single-user dashboard that runs on a personal computer. A reproducible demo with clearly labeled synthetic data will let users explore the full forecasting workflow without connecting a device or providing API credentials.

| Workflow | Planned experience |
| --- | --- |
| Record and import | Add or edit body measurements and import historical observations from CSV. |
| Explore trends | Review activity, sleep, and body measurements over time. Compare raw observations with rolling averages and identify gaps in the data. |
| Forecast | Start with body weight trends. Show the forecast horizon, assumptions, and limitations, or explain which observations are missing. |
| Review accuracy | Compare saved forecasts with later observations and inspect errors by forecast horizon. |

## How forecasts will be evaluated

[Run the walk-forward demo](docs/analytics/BACKTESTING.md) to compare persistence, seven-day moving average and simple exponential smoothing on the fictional calendar.

1. **Start with simple baselines.** Compare the last observed value, rolling averages, and exponential smoothing. Adopt more complex models only when they improve performance on unseen observations.
2. **Test in chronological order.** Move the forecast date forward through historical data. At each date, use only information available at that time.
3. **Preserve each prediction.** Save the model version, data cutoff, assumptions, and predicted values so later model updates cannot rewrite earlier results.
4. **Report accuracy by horizon.** Show mean absolute error, root mean squared error, and signed error to reveal systematic overprediction or underprediction. Where prediction intervals are supported, report how often observations fall inside them.

Activity and sleep duration are the next forecasting targets. Body composition forecasts will require suitable measurements and validated models. When evidence is insufficient, the dashboard will explain the gap and withhold the estimate.

## Planned data sources and privacy

- **Wearables** — The [Fitbit Air integration study](docs/integrations/GOOGLE_HEALTH.md) covers Google Health API v4, read-only OAuth scopes and a 90-day backfill.
- **Body measurements** — Support manual entry and investigate Huawei CH18 scale exports and Apple Health imports.
- **Nutrition** — Let users review food and portion estimates from meal photos before calculating nutrients from a nutrition database.

The [input source feasibility review](docs/integrations/INPUT_SOURCES.md) covers device compatibility, local imports, meal analysis and proposed API routes. Google Health sync is live locally. The [Personal dashboard](docs/development/DASHBOARD.md#log-a-meal) supports up to six photos per meal, dish-level portions, automatic USDA matching, optional text-only AI nutrition estimates for unmatched foods and one final review before saving. Daily charts aggregate confirmed meals and prefer explicit daily totals for each nutrient.

The design keeps personal records in a local PostgreSQL database and separates them from demo data. External services, including cloud-based photo analysis, may require sending data off the device. The app should explain what would be shared before a user enables those features. Keep personal exports, photos, and credentials out of version control.

## Technical Architecture

The [system design](docs/architecture/SYSTEM_DESIGN.md) describes the local deployment and how personal and demo data stay separate. The [data flow](docs/architecture/DATA_FLOW.md) follows a measurement from import to forecast evaluation.

See the [entity relationship diagrams](docs/database/ERD.md) for relationships and an example correction history, and the [data dictionary](docs/database/DATA_DICTIONARY.md) for field types, units and constraints.

The proposed design for Trajectory uses a modular monolith with separate components for ingestion, analysis, forecasting, and the web interface.

```mermaid
flowchart TD
    Sources[Manual entries, CSV, and synthetic data] --> Raw[Raw observations in PostgreSQL]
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
| Web interface | React, TypeScript, Vite, Tailwind CSS, Recharts, TanStack Query |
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
| 4 | Add meal logging, photo-assisted food recognition, and nutrient estimates. Follow up with a [local USDA nutrient cache](docs/integrations/MEAL_PREVIEW.md#planned-usda-nutrient-cache). |
| 5 | Compare hypothetical routines and evaluate personalized models against the baselines. |
| 6 | Improve mobile usability, accessibility, privacy, backup, and restore. |

## Interpretation and limits

The platform is intended for personal tracking and exploration. Forecasts describe possible outcomes under stated assumptions. A relationship observed in historical data alone cannot establish what will happen after a change in behavior. Scenario comparisons will show numerical effects only when a model supports that use. The app is not intended for medical diagnosis or treatment.
