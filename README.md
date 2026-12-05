# BudgetAgent

> A multi-tenant SaaS platform where AI agents analyze spend, find savings, and propose budget changes, with a human approving every action.

## Overview

BudgetAgent helps teams understand where their money goes and how to spend it better. Upload or connect transaction data, chat with agents about your spend, and review AI-generated optimization proposals on a dashboard.

**Design principles**

- **The LLM reasons, tools calculate.** All budget math runs in deterministic code (SQL, pandas, OR-Tools), never in the model.
- **Human in the loop.** Agents propose; people approve. No budget change is applied without sign-off.
- **Tenant isolation by default.** Postgres row-level security on every table, plus an append-only audit log.

## Features

- Chat interface with streaming responses
- Dashboard with spend breakdowns, trends, and forecasts
- Automatic transaction categorization that learns from corrections
- Anomaly and waste detection
- Budget reallocation proposals with before/after impact
- Approval workflow with full audit trail
- Multi-tenant workspaces with role-based access
- Usage-based billing

## Architecture

```mermaid
flowchart TD
    UI[Next.js frontend<br/>chat, dashboard, approvals] --> API[FastAPI backend<br/>tenancy, API, SSE]
    API --> AG[LangGraph agents<br/>categorize, analyze, optimize]
    AG --> TOOLS[Deterministic tools<br/>SQL, pandas, OR-Tools]
    AG --> LLM[LLM API]
    AG --> GATE[Approval gate<br/>human review]
    GATE --> WORKER[Worker<br/>jobs, schedules]
    TOOLS --> DB[(Postgres + RLS<br/>pgvector, audit, checkpoints)]
    WORKER --> DB
    API --> AUTH[Clerk<br/>auth]
    API --> PAY[Stripe<br/>billing]
```

## Tech stack

| Layer | Technology |
| --- | --- |
| Frontend | Next.js, TypeScript, Tailwind CSS, shadcn/ui, Recharts, TanStack Query |
| Backend | FastAPI, SQLAlchemy, Alembic, Pydantic |
| Agents | LangGraph with Postgres checkpointer |
| LLM | Claude, Grok, OpenAI (via provider wrapper) |
| Analysis | pandas, SciPy, OR-Tools |
| Database | PostgreSQL, pgvector |
| Queue | Redis with Celery or ARQ |
| Auth | Clerk |
| Billing | Stripe |
| Observability | OpenTelemetry, Langfuse, Sentry |
| Deployment | Docker, Vercel, Fly.io |

## Getting started

### Prerequisites

- Node.js 20+
- Python 3.11+
- Docker and Docker Compose
- An LLM API key, plus Clerk and Stripe test keys

### Environment variables

| Variable | Description |
| --- | --- |
| `DATABASE_URL` | Postgres connection string |
| `REDIS_URL` | Redis connection string |
| `ANTHROPIC_API_KEY` | LLM provider key |
| `CLERK_SECRET_KEY` | Clerk backend key |
| `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` | Clerk frontend key |
| `STRIPE_SECRET_KEY` | Stripe API key |
| `STRIPE_WEBHOOK_SECRET` | Stripe webhook signing secret |

## Project structure

```
budget-agent/
├── frontend/        # Next.js app
├── backend/
│   ├── app/
│   │   ├── api/         # routes
│   │   ├── agents/      # LangGraph graphs
│   │   ├── tools/       # deterministic tools
│   │   ├── models/      # SQLAlchemy models
│   │   └── core/        # config, auth, tenancy
│   └── migrations/
├── docker-compose.yml
└── README.md
```

## Roadmap

- [ ] Auth, tenants, and row-level security
- [ ] Budget and transaction schema with CSV import
- [ ] Categorization and analysis agents
- [ ] Approval workflow and audit log
- [ ] Dashboard and chat UI
- [ ] Stripe billing and usage metering
- [ ] Bank and accounting integrations
- [ ] Scheduled alerting agents

## Security

- Tenant data is isolated with Postgres row-level security.
- Every agent action is recorded in an append-only audit log.
- Secrets are never stored in the database or committed to the repository.

To report a vulnerability, please open a private security advisory on GitHub.

## Contributing

Contributions are welcome.

1. Fork the repository
2. Create a branch: `git checkout -b feature/your-feature`
3. Commit your changes
4. Open a pull request

## License

Distributed under the MIT License. See `LICENSE` for details.
