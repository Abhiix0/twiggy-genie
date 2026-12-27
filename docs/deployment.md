# Deployment rehearsal for P07

P08.5 uses browser-native speech and the existing authenticated Next proxy. It needs no speech credentials or infrastructure. Confirm that `GET /api/commerce/orders/{id}/events` stays an SSE response through the deployed proxy and that the browser resumes from a current snapshot after the backend closes its 55-second stream. [P08.5 manual checks](p085-manual-acceptance.md)

P06.6 only prepares and tests the configuration locally. Before publishing or enabling Groq, obtain Abhi's approval and resolve the dataset and derived-artwork publication rights. The installed lockfiles target Python 3.14.2 with uv 0.11.11, and Node 24 with npm 11.6.2. The publicly hosted service may use an updated Node 24 patch. Record the actual runtime versions and deployment SHA. [Vercel Node versions](https://vercel.com/docs/functions/runtimes/node-js/node-js-versions) · [Render Python](https://render.com/docs/python-version) · [Render uv](https://render.com/docs/uv-version)

## GitHub and data rights

Review the local repository and compare it with the approved target. Treat remote URLs containing credentials as secrets and avoid copying terminal headers or authentication output into the report. If the original challenge ZIP is supplied, run `python scripts/audit_dataset.py --archive <local-zip>` and compare its reported SHA-256 with an independently supplied expected checksum. The six approved design references are separate from the dataset ZIP.

```sh
git status --short --branch
git remote -v
git log -5 --oneline
git log --all -- data apps/web/public/food
git ls-files -- '.env' '.env.local' 'apps/web/.env.local'
gitleaks git --redact --no-banner --log-opts=--all .
gh repo view OWNER/REPO --json url,visibility,createdAt,defaultBranchRef
```

Check repository creation timing against the brief and keep the intended branch and visibility explicit. The current Git history includes the extracted dataset and a derived image manifest. An ignored local copy or deleting files at the tip would leave earlier commits accessible. Keep the working history private while rights are unresolved. Where the terms permit private processing, provision the original dataset privately to a restricted operator machine or an explicitly authorized private CI runner. Keep it outside public artifacts, use the same audit and seed commands, and never substitute generated records for the evaluation. If public redistribution is prohibited, obtain a competition-approved publication plan that addresses the existing history before any public push.

The local fixture runner expects the six original files under `data/twiggy_genie_v1/`. In an authorized private CI checkout, place `README.md`, `restaurants.json`, `restaurants.csv`, `dishes.json`, `dishes.csv`, and `intents.json` in that directory before the audit and database seed jobs. Ensure the private provisioning step does not upload the files as artifacts. An operator may seed directly from a private extracted directory with `--source` when no evaluation runner is involved.

After authorization and approval of the exact reviewed commit and the remote destination, use a normal fast-forward push and record the required workflow run URL and conclusions for that commit. Change visibility through GitHub Settings only with separate approval. [GitHub visibility](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/managing-repository-settings/setting-repository-visibility) · [GitHub workflow runs](https://docs.github.com/en/actions/how-tos/monitor-workflows/view-workflow-run-history)

```sh
git push origin HEAD:main
gh run list --repo OWNER/REPO --commit APPROVED_SHA --json databaseId,headSha,status,conclusion,url
gh run view RUN_ID --repo OWNER/REPO --json url,headSha,conclusion,jobs
```

## Supabase database and authentication

Prefer the Supabase **Session pooler** on port 5432 for Render and operator work. It supports IPv4 and preserves the session settings and prepared-statement behavior this backend uses. Copy the exact pooler hostname and role from the dashboard. The pooler login is `ROLE.PROJECT_REF`, while the direct database username omits the project suffix. Use the direct connection only when the actual runner can reach it. Use `postgresql+psycopg`, URL-encoded credentials, `sslmode=verify-full`, and the project CA from **Database → Settings → SSL Configuration**. Use a migration owner for operator work and a separate backend login for Render. [Supabase connection modes and certificate verification](https://supabase.com/docs/guides/database/connecting-to-postgres) · [Supabase database roles](https://supabase.com/docs/guides/database/postgres/roles)

```dotenv
DATABASE_URL=postgresql+psycopg://ROLE.PROJECT_REF:ENCODED_PASSWORD@SESSION_POOLER_HOST:5432/postgres?sslmode=verify-full&sslrootcert=/path/to/project-ca.pem
SUPABASE_URL=https://PROJECT_REF.supabase.co
SUPABASE_AUDIENCE=authenticated
```

Set `DATABASE_URL` as an ignored environment secret on the authorized operator machine. Back up existing application data before migrations. Apply the migration and seed before routing traffic to the new backend. Migrations and repeat seeding do not recreate existing Supabase Auth users. On first sign-in after upgrade, the backend still resolves the signed subject to the existing Twiggy identity and prompts for a profile only if needed. Never import real auth accounts through the catalogue seed.

For a Windows operator checkout, keep the owner URI in `.local/supabase-database-url` (or its `.txt` variant) and the downloaded CA in `.local/supabase-ca.crt`. Leave `.env` and `compose.yaml` pointing at local development. In a dedicated PowerShell session at the checkout root, load the owner DSN without displaying it. Use the exact Session pooler URI with the password already percent-encoded in the file. The runtime DSN for Render uses the separate backend role.

```powershell
$uriFile = if (Test-Path -LiteralPath .local/supabase-database-url) { '.local/supabase-database-url' } else { '.local/supabase-database-url.txt' }
$rawDsn = (Get-Content -LiteralPath $uriFile -Raw).Trim()
$caPath = [uri]::EscapeDataString((Resolve-Path -LiteralPath .local/supabase-ca.crt).Path)
$baseDsn = ($rawDsn -split '\?', 2)[0] -replace '^postgres(?:ql)?(?:\+psycopg)?://', 'postgresql+psycopg://'
$env:DATABASE_URL = "$baseDsn`?sslmode=verify-full&sslrootcert=$caPath"
$env:APP_ENV = 'production'
$env:GENIE_PROVIDER_MODE = 'disabled'
```

Verify the database with a read-only connection before the commands below. Inspect `twiggy`, `public.alembic_version`, `auth`, and the other managed schemas. If `public.alembic_version` contains another migration chain, stop and review ownership. Take a backup of existing Twiggy data before upgrading it. Keep the working session private and close it after the operation to discard its environment variables.

```sh
python scripts/audit_dataset.py
cd apps/server
uv sync --locked
uv run --locked alembic upgrade head
uv run --locked alembic current
uv run --locked alembic check
uv run --locked python -m twiggy.catalogue.seed --source /private/path/twiggy_genie_v1
uv run --locked python -m twiggy.catalogue.seed --source /private/path/twiggy_genie_v1
uv run --locked python -m twiggy.cleanup_evaluators
```

The seed validates the source and reports 120 restaurants and 3,000 dishes. Its second run must report `new_import: false`. The cleanup command defaults to dry run and prints counts only. On `--apply`, it deletes evaluator identities whose tokens expired at least seven days ago only if they have no conversation, quote, order, or cart edits. It also removes quota windows older than 30 days. Operator-reviewed retention protects evaluation evidence and keeps human records out of cleanup.

Configure the Auth Site URL as `https://WEB_HOST` and the additional redirect URL as `https://WEB_HOST/auth/callback`. Use asymmetric JWT signing keys and the project publishable key. Use separate exact redirects for authorized preview deployments if needed. [Supabase redirects](https://supabase.com/docs/guides/auth/redirect-urls)

### Data API and database roles

Keep `twiggy` out of the Data API exposed schemas. Check on the host with an anonymous REST request using `Accept-Profile: twiggy`, then inspect effective schema, table, column, and routine grants for `anon` and `authenticated` in PostgreSQL. Also review default privileges, RLS flags, and any exposed views or security-definer routines that read the application schema. Twiggy uses Supabase Auth and accesses commerce through FastAPI. Where the project has no other Data API consumers, disable the Data API in **Project Settings → Data API** and retest Auth separately. This is a project setting, so verify other consumers before changing it. [Supabase Data API controls](https://supabase.com/docs/guides/api/securing-your-api) · [Supabase custom schemas](https://supabase.com/docs/guides/api/using-custom-schemas)

Apply role changes as the object owner after inspecting live grants. Scope any revokes to the `twiggy` schema and Twiggy-owned `public.alembic_version`. Avoid changing the privileges or RLS policies of existing `auth`, `storage`, or unrelated `public` objects. Create a separate login `twiggy_runtime` without inherited administrative roles, DDL privileges, or RLS bypass. Set its password using a protected prompt such as interactive `psql`'s `\password twiggy_runtime`. The runtime needs read access to its revision record and the private commerce schema, plus specific write privileges for account, cart, quote, order, conversation, and quota operations. PostgreSQL requires an update privilege on at least one column even for the user and catalogue row locks used by checkout. Granting `UPDATE (id)` on those tables permits the locks without granting updates to prices, metadata, or user attributes. Verify the runtime role with a real checkout before deployment. [PostgreSQL row-lock privileges](https://www.postgresql.org/docs/18/sql-select.html)

For the current migration head, the runtime grant set is:

```sql
BEGIN;
GRANT USAGE ON SCHEMA twiggy TO twiggy_runtime;
GRANT SELECT ON TABLE public.alembic_version TO twiggy_runtime;
GRANT SELECT ON ALL TABLES IN SCHEMA twiggy TO twiggy_runtime;
GRANT INSERT ON twiggy.users, twiggy.profiles, twiggy.access_tokens, twiggy.carts,
  twiggy.cart_items, twiggy.checkout_confirmations, twiggy.orders, twiggy.order_items,
  twiggy.order_events, twiggy.genie_conversations, twiggy.genie_turns, twiggy.genie_messages,
  twiggy.genie_tool_runs, twiggy.quota_windows, twiggy.provider_leases TO twiggy_runtime;
GRANT UPDATE ON twiggy.profiles, twiggy.access_tokens, twiggy.carts, twiggy.cart_items,
  twiggy.checkout_confirmations, twiggy.orders, twiggy.genie_conversations, twiggy.genie_turns,
  twiggy.quota_windows TO twiggy_runtime;
GRANT UPDATE (id) ON twiggy.users, twiggy.restaurants, twiggy.dishes TO twiggy_runtime;
GRANT DELETE ON twiggy.cart_items, twiggy.provider_leases TO twiggy_runtime;
COMMIT;
```

## Persistent FastAPI backend

Set the Render service root to `apps/server`, `PYTHON_VERSION=3.14.2` and `UV_VERSION=0.11.11`. The native runtime supplies `PORT`; `twiggy.serve` binds `0.0.0.0` in production and resolves internal MCP to `http://127.0.0.1:$PORT/mcp`. The host runs the application, while the authorized operator runs migrations and data provisioning separately. A Dockerfile or hosting blueprint would add a second packaging or deployment path at this stage. The existing locked native build and launch command are sufficient for the rehearsal. [Render port binding](https://render.com/docs/web-services) · [Render health checks](https://render.com/docs/health-checks)

```sh
# Build
uv sync --locked --no-dev
# Start on Render's assigned hostname
MCP_ALLOWED_HOSTS="[\"${RENDER_EXTERNAL_HOSTNAME:?}\",\"127.0.0.1:*\"]" uv run --locked --no-dev python -m twiggy.serve
```

```dotenv
APP_ENV=production
DATABASE_URL=postgresql+psycopg://TWIGGY_RUNTIME_ROLE.PROJECT_REF:ENCODED_PASSWORD@SESSION_POOLER_HOST:5432/postgres?sslmode=verify-full&sslrootcert=/etc/secrets/supabase-ca.crt
SUPABASE_URL=https://PROJECT_REF.supabase.co
SUPABASE_AUDIENCE=authenticated
MCP_ALLOWED_HOSTS=["BACKEND_HOST","127.0.0.1:*"]
MCP_ALLOWED_ORIGINS=[]
TRUSTED_PROXY_IPS=[]
GENIE_PROVIDER_MODE=disabled
GENIE_EVAL_LIVE_ENABLED=false
GENIE_USER_REQUESTS_PER_MINUTE=20
GENIE_IP_REQUESTS_PER_MINUTE=180
GENIE_GLOBAL_REQUESTS_PER_MINUTE=600
GENIE_PROVIDER_CONCURRENCY=1
GENIE_PROVIDER_CALLS_PER_MINUTE=5
GENIE_PROVIDER_CALLS_PER_DAY=35
GENIE_PROVIDER_TOKENS_PER_MINUTE=7000
GENIE_PROVIDER_TOKENS_PER_DAY=85000
```

In Render's **Environment → Secret Files**, upload the downloaded PEM certificate as `supabase-ca.crt`. Render exposes it at `/etc/secrets/supabase-ca.crt` at runtime. Set the `DATABASE_URL` secret to the restricted runtime role's session-pooler URI above. Render supplies `PORT`; leave `GENIE_MCP_URL` unset so `twiggy.serve` selects that port. Use `/api/ready` for the health check path. [Render secret file provisioning](https://render.com/docs/configure-environment-variables)

Set the database and Supabase variables from the preceding section. Include every intended external backend hostname explicitly and any additional exact HTTPS browser Origin required by an authorized MCP client. Ordinary SDK and same-origin web use can leave `MCP_ALLOWED_ORIGINS=[]`. The app reads the server-resolved peer, and the launcher trusts proxy headers only from explicitly configured proxy IPs or CIDRs. Validate that a selected proxy sanitizes incoming forwarding headers before enabling its range. If left empty, hosts or the Vercel backend-for-frontend can share source buckets. Tune source limits after verification while retaining the per-user and global bounds. Both connection modes share the PostgreSQL quota state between instances.

A green `/healthz` checks liveness. Configure `/api/ready` as the traffic gate. It checks the migration revision and seeded catalogue. Readiness does not depend on the model. Keep Groq disabled for initial staging. If live testing is approved, use `GENIE_PROVIDER_MODE=groq` and the ignored backend-only `GROQ_API_KEY`. Set the account-appropriate rate and daily token caps. To enable a separate estimated spending ceiling, set `GENIE_PROVIDER_BUDGET_NANOS` in nano-USD and both `GENIE_INPUT_PRICE_NANOS` and `GENIE_OUTPUT_PRICE_NANOS` in nano-USD per token. For example, a provider rate of $0.17 per million input tokens is 170 nano-USD per input token. Check the actual model and account before setting prices; the internal estimate cannot determine the provider invoice. [Groq model pricing](https://console.groq.com/docs/models) · [Groq rate limits](https://console.groq.com/docs/rate-limits)

Render documents free-service spin-down after 15 minutes idle and a roughly one-minute wake-up. That can exceed a browser commerce request or an independent client's timeout. Warm staging before demonstrations, measure a cold start separately, and verify required availability with Abhi before the submission window. Check that proxies pass `Authorization`, preserve exact `/mcp`, and stream SSE without buffering. Genie sends heartbeats every two seconds while waiting and uses a 45-second default turn limit. Restart recovery and provider reservations use PostgreSQL. [Render free service limits](https://render.com/docs/free)

## Vercel Next.js frontend

### P08.3 sign-in and backend readiness

The browser checks its Supabase session, then attempts the authenticated profile read on the normal fast path. If the read fails with a transport or transient service error, the authenticated web proxy probes Render’s `/api/ready` with capped backoff for up to 72 seconds. The proxy checks the configured backend origin and the readiness response shape. The Vercel route declares `maxDuration=150`. Verify the project’s function duration setting supports that value. The browser retries the profile read once after readiness and preserves the signed-in session if startup times out. [Vercel function duration](https://vercel.com/docs/functions/configuring-functions/duration) · [Render cold starts](https://render.com/docs/free#spinning-down-on-idle)

Set root directory `apps/web`, framework Next.js, Node major `24.x`, install command `npm ci --no-fund --no-audit`, and build command `npm run build`. Choose an environment allowed by Abhi. The app's authenticated Route Handler streams responses through the existing Node runtime and declares a maximum request duration of 150 seconds. Check the selected plan supports that duration. The production cookie flags use the explicit HTTPS web origin. Configure the exact same URL in Supabase Auth. [Vercel build settings](https://vercel.com/docs/builds/configure-a-build) · [Vercel function duration](https://vercel.com/docs/functions/configuring-functions/duration)

```dotenv
TWIGGY_SUPABASE_URL=https://PROJECT_REF.supabase.co
TWIGGY_SUPABASE_PUBLISHABLE_KEY=PROJECT_PUBLISHABLE_KEY
TWIGGY_WEB_ORIGIN=https://WEB_HOST
TWIGGY_BACKEND_ORIGIN=https://BACKEND_HOST
TWIGGY_PUBLIC_MCP_URL=https://BACKEND_HOST/mcp
```

## Hosted verification after approval

### Groq Free activation for signed-in users

Before applying these settings, verify the exact Render key’s organization, current request and token headroom, and project limits in Groq Console. Use allocations within the actual remaining allowance, accounting for traffic from any other keys. Keep evaluator model access disabled. [Groq limit definitions](https://console.groq.com/docs/rate-limits)

```text
GENIE_PROVIDER_MODE=groq
GROQ_MODEL=openai/gpt-oss-20b
GENIE_EVAL_LIVE_ENABLED=false
GENIE_PROVIDER_CALLS_PER_MINUTE=5
GENIE_PROVIDER_CALLS_PER_DAY=35
GENIE_PROVIDER_TOKENS_PER_MINUTE=7000
GENIE_PROVIDER_TOKENS_PER_DAY=85000
GENIE_PROVIDER_CONCURRENCY=1
GENIE_PROVIDER_SECONDS=12
GENIE_TOOL_SECONDS=12
GENIE_TURN_SECONDS=45
SIM_SPEED_FACTOR=6
```

Set the backend-only `GROQ_API_KEY` in Render privately. The values above are ceilings. Production clamps higher quota values to these ceilings. PostgreSQL reservations include the preceding token bucket so starts on either side of a minute boundary share capacity. A missing key leaves the catalogue and provider-independent queries available. Sign in with a verified disposable account to validate one authorized provider turn after enabling it. Verify checkout and cancellation with a fresh order because stored simulator deadlines survive deployment.

The reservation uses compact serialized UTF-8 bytes as a conservative bound for the application input, plus the existing 2,048-token framing allowance and configured output allowance. The projection limits repeated schema and response fields. Upstream framing remains an estimate until validated against authorized reported usage. The provider-independent regression tests run with the same production ceiling and no model access. [OpenAI GPT-OSS tokenizer](https://github.com/openai/gpt-oss/blob/main/gpt_oss/tokenizer.py) · [P08.4 admission measurements](p084-report.md#provider-admission)

1. Run `curl --fail https://BACKEND_HOST/healthz` and `curl --fail https://BACKEND_HOST/api/ready`. Verify unauthenticated `/mcp` returns 401 and `/mcp/` returns 404. Check the public endpoint with an independent SDK client using a freshly issued evaluator token. Never print or save the bearer. [SDK workflow](p03-mcp.md)
2. In a disposable browser account, verify signup callback, restored session, cookie flags, Profile, menu/cart, and checkout. Verify an incorrect Origin is rejected. Check after idle and after a controlled backend restart.
3. Inspect SSE timing in a browser or independent client on the public origin. Verify heartbeats or turn events arrive incrementally, a cancellation ends the turn, and reconnect reflects authoritative state. With Groq disabled, ask Genie to show the cart and to find biryani restaurants within the current food budget. Both requests should use authenticated tools and return grounded results or a catalogue no-match. A complex unsupported request should explain that the model is unavailable. Use live cases only under a separate authorization.
4. Record the final commit, hosted CI URL, host URLs, runtime versions, and the independent test evidence. The local fixture results cannot establish hosted readiness or live provider quality.
