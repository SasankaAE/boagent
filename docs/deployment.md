# Boagent deployment

This file prepares a deploy. It does not create or change Render, Vercel, or Supabase resources. Apply `render.yaml` only when a deploy is requested.

## Local

- Postgres 16 from `docker-compose.yml` on port 5432.
- The Compose bootstrap user is a superuser so the image can start. `docker/init-roles.sql` then creates `boagent_owner` and `boagent_app` as `NOSUPERUSER NOBYPASSRLS`. Application migrations and tests use those roles.
- The local role passwords are `boagent_owner` and `boagent_app`. Production rejects those passwords and any database URL that uses them, `localhost`, or `127.0.0.1`.
- API: `http://127.0.0.1:8000`. Web: `http://localhost:3000`.
- Copy `apps/api/.env.example` and `apps/web/.env.example` to `.env` files. Those copies stay untracked.
- `.gitignore` ignores `.env` and `.env.*`, and keeps `.env.example`.

## Environment variables

No secret value belongs in the repo, the image, or `render.yaml`. `sync: false` means the value is typed in the host's dashboard. `generateValue` means Render creates a random value and stores it there.

### API, local

| Variable | Purpose |
| --- | --- |
| `SUPABASE_URL` | Auth project URL. |
| `SUPABASE_JWT_AUD` | JWT audience. Local and production use `authenticated`. |
| `SUPABASE_PUBLISHABLE_KEY` | Sent as `apikey` on the Auth user lookup. It is not the secret key. |
| `DATABASE_URL` | `boagent_owner` URL. Alembic uses it. |
| `DATABASE_URL_APP` | `boagent_app` URL. The running API uses it. |
| `CORS_ORIGINS` | Browser origins allowed to call the API. |
| `ADMIN_API_TOKEN` | Empty leaves the plan route unregistered. In production a non-empty token must be at least 32 characters. |
| `SUPABASE_SECRET_KEY` | Empty until account deletion needs it. Used only for the Auth admin delete. Never a web variable. |

Leave `BOOTSTRAP_DATABASE_URL`, `BOAGENT_OWNER_PASSWORD`, and `BOAGENT_APP_PASSWORD` empty locally. They are the production path below.

### API, production

Render sets `PORT`. The process binds `0.0.0.0:$PORT`. `BOAGENT_ENV=production` is set by the blueprint.

The web service receives only the app-role URL. It does not receive `BOOTSTRAP_DATABASE_URL`, `BOAGENT_OWNER_PASSWORD`, or `DATABASE_URL`. Render cannot hide an env var from the running process while still giving it to a pre-deploy command on the same service, so this service has no pre-deploy command. Role creation and Alembic run from the operator's machine. If any of those three variables is added to the service later, the API refuses to start.

`ADMIN_API_TOKEN` is not set on the service. The plan route stays unregistered. Set the token only for the few minutes a plan change needs, then remove it and redeploy so the route is gone again. A non-empty production token must be at least 32 characters.

| Variable | Source |
| --- | --- |
| `DATABASE_URL_APP` | `sync: false`. The `boagent_app` URL on the private host. The username must be `boagent_app`. |
| `SUPABASE_URL` | `sync: false`. The `boagent-prod` project URL. |
| `SUPABASE_JWT_AUD` | `authenticated`. |
| `SUPABASE_PUBLISHABLE_KEY` | `sync: false`. The `boagent-prod` publishable key. |
| `SUPABASE_SECRET_KEY` | `sync: false`. The `boagent-prod` secret key. |
| `CORS_ORIGINS` | `sync: false`. The production web origin. |

### Off-Render backup job

This job is not the API process and does not run on Render.

| Variable | Purpose |
| --- | --- |
| `BACKUP_DATABASE_URL` | Admin connection used only for `pg_dump`. Not stored on the API service. |
| `BACKUP_ENCRYPTION_KEY` | Base64 of 32 random bytes. Not stored on the API service. |

### Web

| Variable | Purpose |
| --- | --- |
| `NEXT_PUBLIC_SUPABASE_URL` | Browser Auth URL. |
| `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` | Browser Auth key. |
| `NEXT_PUBLIC_API_URL` | Render API origin. |
| `NEXT_PUBLIC_CONTACT_EMAIL` | Printed on the privacy page. Empty shows that no address is configured. |

The `NEXT_PUBLIC_` prefix exposes these values to the browser. `SUPABASE_SECRET_KEY` is never one of them. The old anon and service-role names are not used.

## Production shape

- Web on Vercel, root directory `apps/web`. API on Render, image from `apps/api/Dockerfile`, health check `/health`. One paid web instance so it does not spin down.
- Render Postgres 16 in Singapore, same region as the API. The IP allow list is empty, so only the private network can connect. The running service has `DATABASE_URL_APP` only. `python -m app.roles` and `alembic upgrade head` run on the operator's machine, as `boagent_owner`, and are not part of the web service.
- Both roles are `NOSUPERUSER NOBYPASSRLS`. The Render admin login may be a superuser. It is not the application login, and it is not an env var on the API service.
- `autoDeployTrigger` is `off` until a deploy is requested.
- Production Auth is a separate Supabase project, `boagent-prod`, in Singapore, created only when a public launch is requested. Local development and the private test share the existing Free project `boagent-dev`. This preparation does not create or pause any Supabase project.
- The image copies the application and Alembic. It does not copy `.env` files or tests. The final process is not root.

## Private test

This is the $0 shape. It is not the paid launch below. Nothing in this section is created until a deploy is requested.

Resources: Render workspace Hobby, web service `boagent-api` on `free`, Postgres `boagent-db` on `free` in Singapore, and one Vercel Hobby project with root directory `apps/web`. Auth is the existing Free project `boagent-dev`, the same project local development already uses. Do not create another Free project for this test, and do not point the test at `boagent-prod`.

`boagent-dev` settings for the shared local and private-test Auth:

1. Site URL: keep one origin, either `http://localhost:3000` or `https://<vercel-host>`.
2. Redirect URLs, all four: `http://localhost:3000/login`, `http://localhost:3000/reset-password`, `https://<vercel-host>/login`, and `https://<vercel-host>/reset-password`. Signup returns to `/login`. Password reset returns to `/reset-password`. The app sends the redirect for the origin it is running on. If that URL is missing from the allow list, Supabase falls back to the Site URL and the link opens the other app.
3. Signing keys: use the asymmetric signing key already on `boagent-dev` (the JWT signing-key page, not the legacy shared secret). The API reads that project's JWKS and rejects symmetric algorithms. Put that project's URL and publishable key in the Vercel `NEXT_PUBLIC_` variables, and its URL, publishable key, and secret key in the Render API env. Do not put the legacy JWT secret on the API. Those are the same values as the local `.env` files. Do not commit them.
4. Custom SMTP: in `boagent-dev`, open the Auth email settings and enable custom SMTP. Enter the SMTP host, port, username, password, and sender address there. The built-in Supabase mailer is not used. Those values stay in the Supabase dashboard. The same mail settings send local and private-test mail.

Sharing one Auth project has these risks:

- One person has one Auth user. A local signup is a private-test user, and the reverse. Password changes, email confirmation, and Auth deletion apply to both. The ledgers do not: local rows stay in Compose Postgres, and private-test rows stay on the free Render database.
- Deleting the Auth user from either place removes sign-in for both. The other database can still hold that person's rows until its own reconcile or replay removes them.
- The publishable key, secret key, signing key, custom SMTP, and email-confirmation setting are shared. A change made for localhost changes the private test.
- The Free project can pause after about a week of low Auth-database activity. A pause stops login, password reset, and token issuance for both local and the private test. It does not delete the Render ledger.
- Production must not use `boagent-dev`. A later public launch creates `boagent-prod` and points only the production env vars at it.

The free web service spins down after 15 minutes without a request. Free Postgres expires 30 days after creation. It then stays unavailable for a 14-day grace period, and Render deletes it after that grace period. Free Postgres has no backups and no point-in-time recovery. The 3-day recovery window described for a Hobby workspace applies to paid Postgres, not to this free database.

Before the expiry date, export the database from your computer:

1. Add only your current IP to the database allow list.
2. `pg_dump` with the external admin URL. Encrypt the dump with `BACKUP_ENCRYPTION_KEY` and store `boagent-YYYY-MM-DD.bin` outside Render, as in the off-Render backup steps.
3. Remove your IP so the allow list is empty again.

The blueprint keeps `ipAllowList` empty, so only the private network can connect. A free web service has no pre-deploy command, no shell, and no one-off job, and a Docker service has no separate build command. Migrations cannot run there. For each migration, add only your current IP, run `python -m app.roles` and `alembic upgrade head` from your computer, then remove that IP before doing anything else. The admin URL and the owner password stay in that shell. They are not added to the web service.

## Production Auth

Create `boagent-prod` in the Supabase Singapore region when a deploy is requested. Do not point production at `boagent-dev`.

- Signing keys are asymmetric. The API verifies JWTs from the project's JWKS and rejects symmetric algorithms. Do not use the legacy shared JWT secret as the API's verification key.
- Site URL is the production web origin, `https://<production-host>`.
- Redirect URLs are `https://<production-host>/login` and `https://<production-host>/reset-password`. Signup sends people to `/login`. Password reset sends them to `/reset-password`. Do not add the production origin to `boagent-dev`. That project keeps the local and private-test redirects only.
- Confirmation and reset mail use custom SMTP. The host, port, username, password, and sender address are entered in the Supabase dashboard for `boagent-prod`. The built-in Supabase mailer is not the production path. Those SMTP values are not stored in this repo or on the API service.

## Supabase pausing

Free Supabase projects can pause after about a week of low database activity. The ledger is on Render, so a pause does not delete financial rows. It does stop login, password reset, and token issuance. A public launch uses Supabase Pro.

## Monthly cost

Prices were read on 4 December 2026. Render compute prices come from the Render pricing page that day. Vercel and Supabase figures are the ones already recorded in the approved plan, checked the same day. Recheck before paying. Taxes and overages are extra.

Launch shape, one developer, light traffic. The Render workspace stays on Hobby, which is $0 plus the compute below. Render Pro, the $25 workspace tier, is not part of this launch.

| Resource | Plan | Monthly cost |
| --- | --- | --- |
| Vercel | Pro, one deploying seat. Hobby is $0 and is only for a private prototype. | $20 |
| Render web service `boagent-api` | `0.5c-512mb` (0.5 CPU, 512 MB). The free web service spins down after 15 idle minutes and is not the launch choice. | $7 |
| Render Postgres `boagent-db` | `0.1c-256mb` (0.1 CPU, 256 MB). The free database expires after 30 days and is not the launch choice. | $6 |
| Render Postgres storage beyond the included allowance | Expandable storage | $0.30 per GB |
| Supabase Auth | Pro, so the project is not paused. The fee includes Supabase's own database even though the ledger is not stored there. Free is $0 and can pause. | $25 |

Launch total is about **$58 per month** before tax, extra Postgres storage, and usage overages: $20 + $7 + $6 + $25. A private prototype that accepts Auth pauses, Render spin-down, and the 30-day free-database expiry can be $0, and it is not the production shape.

On a Hobby Render workspace the Postgres point-in-time recovery window is 3 days. That is not a substitute for the dump and replay below.

## Stuck account deletions

A deletion can remove the live ledger and still leave the Supabase Auth user if that second call fails. The live database then has one row in `deleted_accounts`, and that row is only the account id.

Find those ids as `boagent_owner`. Row security lets that role read every marker. `boagent_app` can read only the id of the signed-in account.

```sql
select id from deleted_accounts order by id;
```

Compare each id with Supabase Auth. An id that is still an Auth user is a stuck deletion. The email is not stored on the marker. The Auth user record is where the email is visible.

The person finishes it by logging in. Any page under `/app` shows Finish deletion instead of the ledger. They type the account email and submit. That retries the Auth delete and does not recreate the profile or the starter categories. Refreshing or logging in again returns to the same screen until the Auth user is gone.

If that person cannot log in, delete that same Auth user with the API host's secret key:

```text
DELETE {SUPABASE_URL}/auth/v1/admin/users/{id}
Authorization: Bearer $SUPABASE_SECRET_KEY
apikey: $SUPABASE_SECRET_KEY
```

Use the id from `deleted_accounts`. Do not insert a `users` row. A 200, 204, or 404 means the sign-in account is gone.

## Backup and restore

A dump taken before a deletion still contains that account's rows. Restoring it brings those rows back until they are removed again.

### When the live database is lost

The marker table is lost with it, so there is no id file to replay. After `pg_restore --no-owner --role=boagent_owner`:

1. Dry-run the Auth reconcile. This lists restored users who are not in Supabase Auth. A non-200 response, a transport error, a page that is not valid, or a full page that is not followed by a shorter page stops the command. Nothing is deleted.

```text
python -m app.backup reconcile --dry-run
```

2. Read the printed ids. Users who are still in Auth are kept.

3. Apply only after that dry run. Apply fetches Auth again. If that second fetch fails or is partial, it still deletes nothing.

```text
python -m app.backup reconcile --apply
```

The list of restored user ids uses the database admin URL, because forced row security hides other users from `boagent_app` and `boagent_owner`. Set `BOOTSTRAP_DATABASE_URL` in that operator shell only. The deletes then use `DATABASE_URL_APP`. Do not put the admin URL on the API service.

### Stuck deletions

A stuck deletion removed the ledger and then failed to remove the Auth user. Auth still has that person, so the reconcile keeps any restored rows for them. It cannot see the stuck deletion. Handle those from a separate id file saved when the deletion got stuck:

```text
python -m app.backup replay deleted-account-ids.txt
```

That file is one id per line. A line starting with `#` is ignored. Keep it outside the database. A backup of the marker table does not include a deletion that happened after the backup, and it does not survive losing the database unless a copy was stored elsewhere.

### Scheduled off-Render copies

Render's point-in-time recovery stays on Render and, on the Hobby workspace, covers 3 days. It is not the off-site copy.

Once a day, at 02:00 Asia/Colombo, on a computer that is not a Render service:

1. `pg_dump` the database with `BACKUP_DATABASE_URL`. That URL is the admin connection and is not an API env var.
2. Encrypt the dump with `BACKUP_ENCRYPTION_KEY` before writing it. The key is base64 for 32 random bytes. The stored file is `boagent-YYYY-MM-DD.bin`. Plaintext is not written to the destination.
3. Store the ciphertext on a disk or object store you control outside Render.
4. Delete ciphertext older than 30 days. A file dated exactly 30 days ago is kept. A file dated 31 days ago is deleted.

The API service does not have the backup URL or the encryption key.

### Local drill

The automated drill creates two accounts, dumps, deletes one, saves the id file, restores the older dump, and checks that the deleted account's transaction is present until replay. After replay that account's user, category, transaction, and budget are gone, the marker is the id only, and the other account's amount is unchanged. It also restores a dump taken after the deletion and checks that the deleted rows are already absent. Both restored databases keep `boagent_owner` and `boagent_app` as non-superuser roles without `BYPASSRLS`, forced row security on the ledger tables and `deleted_accounts`, table ownership by `boagent_owner`, and `ON DELETE NO ACTION` (`confdeltype` `a`) for `transactions_category_fkey` and `budgets_category_fkey`.

Before public use, repeat that check with a Render logical export into a throwaway database and record the result here. That Render drill has not been run.

## CI

`.github/workflows/tests.yml` runs on push and on pull request. The API job starts Postgres 16, applies `docker/init-roles.sql`, and runs pytest and mypy. The web job runs the tests, the typecheck, and the production build. The workflow uses the local Compose passwords. It is not a production environment.

## Manual steps

Do these only when a deploy is requested. This preparation does not do them. The $0 private test follows the Private test section and reuses `boagent-dev`. The steps below are the paid launch and create a separate `boagent-prod` project.

1. Push the commit that contains `render.yaml` and `apps/api/Dockerfile`.
2. In Render, create a blueprint from this repo. Leave the region as Singapore and the Postgres major version as 16. Both are fixed after creation.
3. Create the Supabase project `boagent-prod` in Singapore. Set the Site URL to `https://<production-host>`. Add redirect URLs `https://<production-host>/login` and `https://<production-host>/reset-password`. Turn on asymmetric signing keys and custom SMTP. Leave `boagent-dev` shared by local development and the private test. Do not point production at it.
4. On your own computer, not on the API service, create `boagent_owner` and `boagent_app` with `python -m app.roles`, then run `alembic upgrade head` as `boagent_owner`. Use passwords that are not the local defaults. Do not copy `BOOTSTRAP_DATABASE_URL`, `BOAGENT_OWNER_PASSWORD`, or `DATABASE_URL` into the web service.
5. When Render asks for the `sync: false` values, enter the `boagent-prod` URL, its publishable key, its secret key, the `boagent_app` database URL, and the production web origin. Leave `ADMIN_API_TOKEN` unset. Leave the database IP allow list empty.
6. Confirm both roles, from a connection that is not the API process:

```sql
select rolname, rolsuper, rolbypassrls
from pg_roles
where rolname in ('boagent_owner', 'boagent_app');
```

`rolsuper` and `rolbypassrls` are both false. Confirm `GET /health` returns `{"status":"ok"}`.
7. In Vercel, import this repo with root directory `apps/web`. Set the four `NEXT_PUBLIC_` variables from `boagent-prod` and the Render origin. Set Render `CORS_ORIGINS` to that Vercel origin.
8. Schedule the daily off-Render encrypted backup on a computer you control. Keep the ciphertext for 30 days.
9. Before public use, restore a logical export into a throwaway database, dry-run the Auth reconcile, and record the check in this file. Keep stuck-deletion ids in a separate file.

## Release check

Health succeeds. A new user can confirm email, choose a currency, add income and an expense, and match a hand-calculated total. A second user cannot read the first user's rows after a commit on a reused connection. Free users receive one recommendation. Logs omit tokens and `SUPABASE_SECRET_KEY`.
