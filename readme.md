# Spend Sense AI Logbook (Smart AI Logbook)

A conversational AI-powered personal expense tracker. Log expenses, add income, and query your spending history — all through natural language chat. Supports English, Hindi, and mixed-language input.

## Screenshots

| Sign up | Chat |
|---|---|
| ![Sign up](docs/screenshots/signup.jpeg) | ![Chat](docs/screenshots/chat.jpeg) |

**Edit and delete expenses** (the Expenses button):

![Expenses panel with Edit and Delete](docs/screenshots/expenses-edit-delete.png)

## Two Ways to Use It

| | Web app (this repo) | Agent skill |
|---|---|---|
| What it is | Django + React chat app with its own login and wallet | A skill your own AI agent loads (Claude Code, Codex, Cursor and others) |
| AI | OpenAI, multi-agent pipeline on the server | Your agent does the understanding, no API key needed |
| Storage | PostgreSQL | Local SQLite file on your machine |
| Needs | Python, Node.js, PostgreSQL, OpenAI key | Python 3.8+ only |
| Get it | Setup instructions below | Free on Agensi: **[Spend Sense AI Logbook](https://www.agensi.io/skills/spend-sense-ai-logbook)** |

The skill is a lightweight, single-user version of the same idea. It logs expenses and income by chat in English, Hindi or Hinglish, and answers questions such as "food ka kharcha last month?". All data stays in `~/.spend-sense/ledger.db`, and it makes no network calls.

## Features

- **Chat-based expense logging** — Type "Chips 50" or "Auto 120" and the AI logs it automatically
- **Follow-up questions** — "Bought coffee" asks "How much did the coffee cost?", and a reply of "50" completes it (remembered for 10 minutes)
- **Edit and delete expenses** — the Expenses button opens a list where you can change or remove an entry; the wallet balance is corrected automatically and a note is added to the chat
- **Income tracking** — "Salary aayi 25000" adds money to your wallet
- **Natural language queries** — "Last month food ka kharcha?" returns aggregated spending data
- **Semantic categorization** — Expenses are auto-classified into reusable categories (e.g., `food_groceries`, `transport_auto`)
- **Broad & specific queries** — "How much on food?" includes every related category (snacks, groceries, meals...)
- **Multilingual support** — Responds in the same language and script as the user's input
- **Per-user time zones** — "today", "kal" and "last month" follow each user's own time zone
- **Wallet balance tracking** — Real-time balance displayed in the chat UI
- **JWT authentication** — Secure login with automatic token refresh
- **Safe by default** — OpenAI timeouts and retries, rate limits, secrets only in `.env`, no message text in INFO logs

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Backend | Django 6.0, Django REST Framework |
| AI/LLM | OpenAI (model set by `OPENAI_MODEL`, default `gpt-6.1-terra`) |
| Database | PostgreSQL |
| Auth | SimpleJWT (access + refresh tokens) |
| Frontend | React 19, Vite 7, Tailwind CSS 4 |
| HTTP Client | Axios (with refresh token interceptor) |
| Routing | React Router v7 |

## Architecture

```
User Message
     │
     ▼
┌────────────────────┐   a pending question from the app? ("How much did the coffee cost?")
│ Follow-up check    │ ─── yes, and the message answers it ──► complete the saved entry
└────────┬───────────┘
         │ no
         ▼
┌─────────────────┐
│ Intent Classifier│ ─── log_expense | add_money | query_analysis | greetings | chitchat
└────────┬────────┘
         │
         ├── log_expense ──► Expense Extractor → Validate → Semantic Resolver → Save + update wallet
         │                    (item or amount missing → ask, and remember the entry)
         │
         ├── add_money ────► Add Money Extractor → Update Wallet Balance
         │
         ├── query_analysis► Query Extractor → Category Selection (1 call) → DB Query → Response Generator
         │
         ├── greetings ────► Greeting Response Generator
         │
         └── chitchat ─────► Chitchat Response Generator (redirects to app usage)
```

Each agent is a focused LLM call with a strict JSON output contract and a fallback. Dates are never computed by the AI: it returns a range name such as `last_month`, and the backend works out the dates in the user's time zone.

## Project Structure

```
spend-sense-AI-logbook/
├── backend/
│   ├── chat/                      # Chat endpoint and AI agents
│   │   ├── llm.py                 # Shared OpenAI client (model, timeout, retries)
│   │   ├── intent_classifier.py
│   │   ├── expense_extractor.py / expense_normalizer.py
│   │   ├── add_money_extractor.py
│   │   ├── query_extractor.py
│   │   ├── query_semantic_agent.py    # Picks the categories a question is about
│   │   ├── semantic_resolver.py       # Maps an expense to a category
│   │   ├── response_generator.py / query_response_generator.py
│   │   ├── gretting_response.py / chitchat_response.py
│   │   ├── services/
│   │   │   ├── expense_pipeline.py    # Extract, validate, categorise an expense
│   │   │   ├── query_pipeline.py      # Answer spending questions
│   │   │   └── pending.py             # Follow-up memory
│   │   ├── views.py                   # ChatView
│   │   └── models.py                  # ChatLogs, PendingEntry
│   ├── records/                   # Expenses: model, edit/delete API, chat notes
│   ├── semantic/                  # Category model and seed data
│   ├── users/                     # Registration, wallet, currency, time zones
│   ├── spend_sense_project/       # settings.py, logging_config.py, root URLs
│   ├── Dockerfile
│   └── .env.example
├── frontend/
│   └── src/
│       ├── pages/                 # Login, Signup, Chat
│       ├── components/            # ExpensesPanel (edit / delete)
│       ├── services/              # API client, auth, chat, records
│       └── context/               # AuthContext
├── docs/screenshots/
├── docker-compose.yml             # db + migrate + backend + frontend
└── readme.md
```

## Getting Started

### Quick start with Docker (recommended)

Needs Docker and an OpenAI API key.

```bash
cp backend/.env.example backend/.env
# edit backend/.env: set OPENAI_API_KEY (the other defaults work with Docker)

docker compose up -d --build
```

This starts the `spend-sense` group: `db` (PostgreSQL 16 on port 5433), `migrate` (applies migrations, then exits), `backend` (http://localhost:8000) and `frontend` (http://localhost:5173). Open http://localhost:5173 and sign up.

| Task | Command |
|------|---------|
| Follow backend logs | `docker compose logs -f backend` |
| Stop everything (data is kept) | `docker compose down` |
| Apply new migrations | `docker compose run --rm --build migrate` |
| Connect to the database | `postgres://spend_sense:spend_sense_dev@localhost:5433/spend_sense` |

`backend/.env` holds your secrets and is never committed.

### Manual setup

#### Prerequisites

- Python 3.12+
- Node.js 20+
- PostgreSQL (or `DATABASE_URL=sqlite:///db.sqlite3` for a quick local run)
- OpenAI API key

#### Backend

```bash
cd backend

# Create virtual environment
python -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Configure environment variables
cp .env.example .env   # then fill in OPENAI_API_KEY, DATABASE_URL and (if DEBUG=0) SECRET_KEY

# Run migrations
python manage.py migrate

# Create superuser (optional)
python manage.py createsuperuser

# Start server
python manage.py runserver
```

#### Frontend

```bash
cd frontend
npm install
npm run dev
```

The frontend runs on `http://localhost:5173` and the backend API on `http://localhost:8000`.

### Configuration

All settings come from environment variables (or `backend/.env`). See `backend/.env.example`.

| Variable | Default | Purpose |
|----------|---------|---------|
| `OPENAI_API_KEY` | required | OpenAI access |
| `DATABASE_URL` | required | `postgres://user:pass@host:5432/db` |
| `SECRET_KEY` | required if `DEBUG` is off | Django secret key |
| `DEBUG` | off | Turn on for local development |
| `OPENAI_MODEL` | `gpt-6.1-terra` | Model used by every AI step. Models get retired, so change it here |
| `OPENAI_TIMEOUT_SECONDS` / `OPENAI_MAX_RETRIES` | `20` / `2` | OpenAI request limits |
| `TIME_ZONE` | `Asia/Kolkata` | Fallback only. Each user's own time zone takes priority |
| `PENDING_ENTRY_TTL_MINUTES` | `10` | How long a follow-up question stays open |
| `JWT_ACCESS_MINUTES` / `JWT_REFRESH_DAYS` | `30` / `7` | Token lifetimes |
| `ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS` | localhost values | Host and browser access |
| `THROTTLE_CHAT`, `THROTTLE_REGISTER`, `THROTTLE_LOGIN`, `THROTTLE_RECORDS` | `30/min`, `10/hour`, `10/min`, `60/min` | Rate limits |
| `NUM_PROXIES` | `0` | Reverse proxies in front of Django (for rate limiting) |
| `LOG_LEVEL` / `LOG_TO_FILE` | `INFO` / off | See Logging below |

### Running the tests

```bash
cd backend
python manage.py test
```

The tests mock all OpenAI calls, so a dummy `OPENAI_API_KEY` is enough. They need `DATABASE_URL` to point at a database the user can create test databases in.

### Logging

The backend uses Python's built-in `logging` module (no extra packages), configured in `spend_sense_project/logging_config.py` and loaded by `settings.py`.

| Variable | Default | Effect |
|----------|---------|--------|
| `LOG_LEVEL` | `INFO` | `DEBUG` also logs user message text and raw LLM output. Use only locally. |
| `LOG_TO_FILE` | off | Set to `1` to also write a rotating file at `backend/logs/app.log`. |

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/auth/login/` | Get JWT access & refresh tokens |
| POST | `/api/auth/refresh/` | Refresh access token |
| POST | `/api/users/register/` | Register new user |
| POST | `/api/users/logout/` | Blacklist refresh token |
| GET / PATCH | `/api/users/timezone/` | Read or change the user's time zone (IANA name, e.g. `Europe/Rome`) |
| GET | `/api/chat/intent-test/` | Fetch chat history |
| POST | `/api/chat/intent-test/` | Send message (triggers AI pipeline) |
| GET | `/api/records/?limit=50&offset=0` | List your expenses, newest first |
| PATCH | `/api/records/<id>/` | Edit item, amount, date or category. The wallet balance is adjusted |
| DELETE | `/api/records/<id>/` | Delete an expense. The amount is returned to the wallet |
| GET | `/api/records/categories/` | Categories available when editing |

## Usage Examples

```
User: "Chai 20"
AI:   "Noted: Chai ₹20."

User: "Bought coffee"
AI:   "How much did the coffee cost?"
User: "50"
AI:   "Noted: coffee for ₹50."

User: "Salary aayi 25000"
AI:   "₹25,000 salary note kar liya."

User: "Last week food pe kitna kharch hua?"
AI:   "Last 7 days mein food pe ₹1,240 kharch hue."
```

Edited an amount in the Expenses panel? The chat gets a line such as
`Edited "coffee": amount INR 50.00 → INR 100.00. Balance: INR 27200.00.`

## How the AI Pipeline Works

1. **Follow-up check** — If the app just asked a question and the message answers it (a bare amount, or a short item name), the saved entry is completed with no extra AI call
2. **Intent Classifier** — Determines what the user wants (log expense, add money, query, greeting, or chitchat)
3. **Extractors** — Pull structured data (amount, label, date) from natural language
4. **Validation** — Amounts must be positive; missing details trigger a question instead of a guess
5. **Semantic Resolver** — Maps an expense to a reusable category, falling back to `miscellaneous` when the AI answer is unusable
6. **Category Selection** — For questions, one call picks every existing category the question is about (broad "food" or specific "packaged snacks"), and never creates new categories
7. **Response Generator** — Converts structured results into natural language, matching the user's language and script

If OpenAI is unavailable, the API answers `503` before saving anything. If it fails after an expense is saved, the user still gets a plain confirmation, so nothing is logged twice.

## 👨‍💻 Developer

**Dhruv Umang Joshi**

* Python AI Developer
* MSc in Computer Science (Artificial Intelligence Track) @ University of Pisa (Fall 2026)
* LinkedIn: https://linkedin.com/in/dhruv-joshi-aa8195241
* GitHub: https://github.com/Dhruv18052003-web

## License

This project is for personal/educational use.
