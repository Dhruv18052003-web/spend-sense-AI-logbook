# Spend Sense AI Logbook (Smart AI Logbook)

A conversational AI-powered personal expense tracker. Log expenses, add income, and query your spending history — all through natural language chat. Supports English, Hindi, and mixed-language input.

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
- **Edit and delete expenses** — the Expenses button opens a list where you can change or remove an entry; the wallet balance is corrected automatically and a note is added to the chat
- **Follow-up questions** — "Bought coffee" asks "How much?", and a reply of "50" completes it (kept for 10 minutes)
- **Income tracking** — "Salary aayi 25000" adds money to your wallet
- **Natural language queries** — "Last month food ka kharcha?" returns aggregated spending data
- **Multi-agent AI pipeline** — Intent classification, semantic resolution, query scoping, and response generation
- **Semantic categorization** — Expenses are auto-classified into reusable semantic concepts (e.g., `food`, `transport`)
- **Broad & specific queries** — "How much on food?" expands to include snacks, groceries, etc.
- **Multilingual support** — Responds in the same language and script as the user's input
- **Wallet balance tracking** — Real-time balance displayed in the chat UI
- **JWT authentication** — Secure login with automatic token refresh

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
┌─────────────────┐
│ Intent Classifier│ ─── Classifies into: log_expense | add_money | query_analysis | greetings | chitchat
└────────┬────────┘
         │
         ├── log_expense ──► Expense Extractor → Expense Normalizer → Semantic Resolver → Save Record
         │
         ├── add_money ────► Add Money Extractor → Update Wallet Balance
         │
         ├── query_analysis► Query Extractor → Semantic Resolver → Query Scope Agent → Semantic Expansion → DB Query → Response Generator
         │
         ├── greetings ────► Greeting Response Generator
         │
         └── chitchat ─────► Chitchat Response Generator (redirects to app usage)
```

Each agent is a focused LLM call with strict JSON output contracts and fallback handling.

## Project Structure

```
spend-sense-AI-logbook/
├── backend/
│   ├── chat/                    # Core chat logic & AI agents
│   │   ├── intent_classifier.py
│   │   ├── expense_extractor.py
│   │   ├── expense_normalizer.py
│   │   ├── add_money_extractor.py
│   │   ├── query_extractor.py
│   │   ├── query_scope_agent.py
│   │   ├── semantic_expansion_agent.py
│   │   ├── semantic_resolver.py
│   │   ├── response_generator.py
│   │   ├── query_response_generator.py
│   │   ├── gretting_response.py
│   │   ├── chitchat_response.py
│   │   ├── views.py            # ChatView API endpoint
│   │   └── models.py           # ChatLogs
│   ├── records/                 # Expense records model
│   ├── semantic/                # SemanticConcept model
│   ├── users/                   # Auth, registration, wallet
│   └── spend_sense_project/     # Django settings & root URLs
├── frontend/
│   ├── src/
│   │   ├── pages/              # Login, Signup, Chat
│   │   ├── services/           # API client, auth, chat services
│   │   └── context/            # AuthContext
│   └── package.json
└── readme.md
```

## Getting Started

### Prerequisites

- Python 3.12+
- Node.js 20+
- PostgreSQL
- OpenAI API key

### Backend Setup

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

### Logging

The backend uses Python's built-in `logging` module (no extra packages), configured in `spend_sense_project/logging_config.py` and loaded by `settings.py`.

| Variable | Default | Effect |
|----------|---------|--------|
| `LOG_LEVEL` | `INFO` | `DEBUG` also logs user message text and raw LLM output. Use only locally. |
| `LOG_TO_FILE` | off | Set to `1` to also write a rotating file at `backend/logs/app.log`. |

### Frontend Setup

```bash
cd frontend

# Install dependencies
npm install

# Start dev server
npm run dev
```

The frontend runs on `http://localhost:5173` and the backend API on `http://localhost:8000`.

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
AI: "Noted — ₹20 spent on chai."

User: "Salary aayi 25000"
AI: "₹25,000 added. Your balance is now ₹24,980."

User: "Last week food pe kitna kharch hua?"
AI: "Last 7 days mein food pe ₹1,240 kharch hue."

User: "List my expenses today"
AI: "Today's expenses: Chai ₹20, Auto ₹120, Lunch ₹180."
```

## How the AI Pipeline Works

1. **Intent Classifier** — Determines what the user wants (log expense, add money, query, greeting, or chitchat)
2. **Extractors** — Pull structured data (amount, label, date) from natural language
3. **Semantic Resolver** — Maps raw labels to reusable semantic concepts, creating new ones when needed
4. **Query Scope Agent** — Decides if a query is "broad" (food → all food subcategories) or "specific"
5. **Semantic Expansion** — For broad queries, finds all related semantic concepts in the database
6. **Response Generator** — Converts structured results into natural language, matching the user's language and script

## 👨‍💻 Developer

**Dhruv Umang Joshi**

* Python AI Developer
* MSc in Computer Science (Artificial Intelligence Track) @ University of Pisa (Fall 2026)
* LinkedIn: https://linkedin.com/in/dhruv-joshi-aa8195241
* GitHub: https://github.com/Dhruv18052003-web

## License

This project is for personal/educational use.
