# Local Competition Dataset Setup

The official **IndiaAI Open Round 2** dataset files are **intentionally excluded** from this public repository to respect competition redistribution boundaries.

## Production Runtime Note
- The deployed **FastAPI backend**, **Streamable HTTP MCP server (`/mcp`)**, and **Gemini AI agent** do **not** read local dataset files at runtime — they read directly from the seeded **Neon PostgreSQL** database (`120` restaurants, `3,000` dishes).

## Authorized Local Setup (Seeding & Running M6 Evaluations)
If you are an authorized competition participant or evaluator with the official dataset package, place the following files inside the local `data/` directory (already ignored by `.gitignore`):

```text
data/
  README.md
  restaurants.json
  restaurants.csv
  dishes.json
  dishes.csv
  intents.json
```

Then seed your PostgreSQL database idempotently and run the local evaluation harness:

```powershell
.venv\Scripts\python.exe -m alembic upgrade head
.venv\Scripts\python.exe -m backend.app.db.seed
.venv\Scripts\python.exe -u -m evals.run_evals --safety
```

Exact dataset IDs (`R001`–`R120`, `D0001`–`D3000`), closed-restaurant flags, spice levels (`0`–`5`), duplicate names, and untrusted prompt-injection test records are preserved untouched in the database.
