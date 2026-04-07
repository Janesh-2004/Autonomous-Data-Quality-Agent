# AI-Powered Data Profiling & Quality Analysis

This project combines a FastAPI backend and a Streamlit frontend for:

- dataset upload and profiling
- AI-assisted data quality analysis
- ADQA recommendation generation
- transformation preview and execution
- relational database analysis for SQLite inputs

## Tech Stack

- Backend: FastAPI, pandas, ydata-profiling, OpenAI/Azure OpenAI client
- Frontend: Streamlit
- Data tooling: NumPy, scikit-learn, statsmodels, visualization libraries

## Project Structure

```text
backend/                  FastAPI app, services, agents, API routes
frontend/                 Streamlit UI and page modules
data/                     Local working data (ignored by Git)
logs/                     Runtime logs (ignored by Git)
profiling_results/        Generated profiling JSON outputs (ignored by Git)
report_results/           Generated HTML reports (ignored by Git)
final_recommendations/    Generated recommendation JSON files (ignored by Git)
```

## Prerequisites

- Python 3.11+ recommended
- Windows PowerShell or a similar shell
- An Azure OpenAI resource if you want AI features enabled

## Setup

1. Create and activate a virtual environment.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

2. Install dependencies.

```powershell
pip install -r requirements.txt
```

3. Create your environment file.

```powershell
Copy-Item .env.example .env
```

4. Edit `.env` and fill in your real Azure/OpenAI values.

Important:
- Do not commit `.env`
- Do not paste real keys into source files
- Rotate any key that may already have been shared outside your machine

## Running the Backend

Run from the project root:

```powershell
uvicorn backend.main:app --reload
```

Backend default URL:

```text
http://localhost:8000
```

## Running the Frontend

In a second terminal from the project root:

```powershell
streamlit run frontend/streamlit_app_new.py
```

Frontend default URL:

```text
http://localhost:8501
```

The frontend is configured to talk to:

```text
http://localhost:8000
```

## Quick Validation

You can run a lightweight frontend import check with:

```powershell
python frontend/test_imports.py
```

## Git Safety Checklist

This repo is prepared so the following stay out of Git:

- `.env` files
- virtual environments
- logs
- generated reports
- uploaded data
- local database files
- zip archives

Before your first push, review:

```powershell
git status
```

If any secret or generated file still appears, stop and fix that before pushing.

## Recommended First Git Commands

If this folder is not already a Git repo:

```powershell
git init -b main
git add .
git commit -m "Initial clean project import"
```

Then connect your remote and push:

```powershell
git remote add origin <your-repo-url>
git push -u origin main
```

## Security Notes

- The existing local environment files contained real credentials and should never be pushed.
- Generated logs may include service endpoint metadata, so they are ignored.
- If a real API key was ever shared outside this machine, rotate it before publishing the repo.

## Supported Inputs

- `.csv`
- `.xlsx`
- `.xls`
- `.db`
- `.sqlite`
- `.sqlite3`
