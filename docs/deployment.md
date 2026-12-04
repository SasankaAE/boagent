# Boagent deployment

Slice 1 runs locally. Dockerfile, `render.yaml`, and a live deploy wait for a later slice, and only when asked.

## Local

- Postgres 16 from `docker-compose.yml` on port 5432.
- The Compose bootstrap user is a superuser so the image can start. `docker/init-roles.sql` then creates `boagent_owner` and `boagent_app` as `NOSUPERUSER NOBYPASSRLS`. Application migrations and tests use those roles.
- API: `http://127.0.0.1:8000`. Web: `http://localhost:3000`.
- Copy `apps/api/.env.example` and `apps/web/.env.example` to `.env` files. Those copies stay untracked.
- Git is initialized and has no commits. `git ls-files` is empty. `.gitignore` ignores `.env` and `.env.*`, keeps `.env.example`, and ignores `*.egg-info/`.
- Web env: `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`, `NEXT_PUBLIC_API_URL`. The `NEXT_PUBLIC_` prefix exposes the publishable key to the browser.
- API env: `SUPABASE_URL`, `SUPABASE_JWT_AUD`, `DATABASE_URL`, `DATABASE_URL_APP`, `CORS_ORIGINS`, `ADMIN_API_TOKEN`, `SUPABASE_SECRET_KEY`. The secret key stays empty until account deletion needs it, and it is never a web env var.
- The old anon and service-role env names are not used.

## Production shape

- Web on Vercel. API on Render, bound to `0.0.0.0:$PORT`, health check `/health`. One paid web instance so it does not spin down.
- Render Postgres holds the ledger. `DATABASE_URL` is `boagent_owner`. `DATABASE_URL_APP` is `boagent_app`. Alembic runs as the owner. The service runs as the app role.
- Supabase Auth uses asymmetric signing keys and required email confirmation. `SUPABASE_SECRET_KEY` stays on the API host and is used only to delete the Auth user after local account deletion. The browser uses `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`.

## Supabase pausing

Free Supabase projects can pause after about a week of low database activity. The ledger is on Render, so a pause does not delete financial rows. It does stop login, password reset, and token issuance. A public launch uses Supabase Pro.

## Monthly cost

Vendor list prices checked on 4 December 2026. Recheck before paying. Taxes are extra.

- Vercel Pro: $20 per deploying seat. Use Hobby only for a private prototype.
- Render web `0.5c-512mb`: $7. The free web service spins down after 15 idle minutes.
- Render Postgres `0.1c-256mb`: $6, plus storage beyond the included allowance at $0.30 per GB. The free database expires after 30 days.
- Supabase Pro: $25 so Auth is not paused.

Launch total is about $58 per month before tax and overages.

## Backup

Before public use, restore a Render logical export into a throwaway database and check one user's totals, the two roles, forced RLS, and the `NO ACTION` category keys. CI will run the same style of drill against Compose once the schema exists.

## Release check

Health succeeds. A new user can confirm email, choose a currency, add income and an expense, and match a hand-calculated total. A second user cannot read the first user's rows after a commit on a reused connection. Free users receive one recommendation. Logs omit tokens and `SUPABASE_SECRET_KEY`.
