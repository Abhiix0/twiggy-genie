# Deployment rehearsal for P07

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

Use the direct connection at port 5432 if the backend and migration runner have working network access to that host. Supabase's shared session pooler at port 5432 is the fallback for IPv4-only connectivity. Use session mode so session settings and prepared statement behavior are predictable. Production remote DSNs require `sslmode=verify-full`. Install the downloaded project CA as a readable file if needed and use URL-encoded credentials. Verify the DSN in the actual execution environment, including hostname and certificate. Use a migration owner for operator work and a separate application role with only the needed table and sequence privileges. Keep the service-role key out of all clients. [Supabase connection modes and certificate verification](https://supabase.com/docs/guides/database/connecting-to-postgres)

```dotenv
DATABASE_URL=postgresql+psycopg://DB_USER:ENCODED_PASSWORD@DB_HOST:5432/DB_NAME?sslmode=verify-full&sslrootcert=/path/to/project-ca.pem
SUPABASE_URL=https://PROJECT_REF.supabase.co
SUPABASE_AUDIENCE=authenticated
```

Set `DATABASE_URL` as an ignored environment secret on the authorized operator machine. Back up existing application data before migrations. Apply the migration and seed before routing traffic to the new backend. Migrations and repeat seeding do not recreate existing Supabase Auth users. On first sign-in after upgrade, the backend still resolves the signed subject to the existing Twiggy identity and prompts for a profile only if needed. Never import real auth accounts through the catalogue seed.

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

## Persistent FastAPI backend

Set the Render service root to `apps/server`, `PYTHON_VERSION=3.14.2` and `UV_VERSION=0.11.11`. The native runtime supplies `PORT`; `twiggy.serve` binds `0.0.0.0` in production and resolves internal MCP to `http://127.0.0.1:$PORT/mcp`. The host runs the application, while the authorized operator runs migrations and data provisioning separately. A Dockerfile or hosting blueprint would add a second packaging or deployment path at this stage. The existing locked native build and launch command are sufficient for the rehearsal. [Render port binding](https://render.com/docs/web-services) · [Render health checks](https://render.com/docs/health-checks)

```sh
# Build
uv sync --locked --no-dev
# Start
uv run --locked --no-dev python -m twiggy.serve
```

```dotenv
APP_ENV=production
MCP_ALLOWED_HOSTS=["BACKEND_HOST","127.0.0.1:*"]
MCP_ALLOWED_ORIGINS=[]
TRUSTED_PROXY_IPS=[]
GENIE_PROVIDER_MODE=disabled
GENIE_EVAL_LIVE_ENABLED=false
GENIE_USER_REQUESTS_PER_MINUTE=20
GENIE_IP_REQUESTS_PER_MINUTE=180
GENIE_GLOBAL_REQUESTS_PER_MINUTE=600
GENIE_PROVIDER_CONCURRENCY=3
GENIE_PROVIDER_CALLS_PER_MINUTE=10
GENIE_PROVIDER_CALLS_PER_DAY=100
GENIE_PROVIDER_TOKENS_PER_DAY=500000
```

Set the database and Supabase variables from the preceding section. Include every intended external backend hostname explicitly and any additional exact HTTPS browser Origin required by an authorized MCP client. Ordinary SDK and same-origin web use can leave `MCP_ALLOWED_ORIGINS=[]`. The app reads the server-resolved peer, and the launcher trusts proxy headers only from explicitly configured proxy IPs or CIDRs. Validate that a selected proxy sanitizes incoming forwarding headers before enabling its range. If left empty, hosts or the Vercel backend-for-frontend can share source buckets. Tune source limits after verification while retaining the per-user and global bounds. Both connection modes share the PostgreSQL quota state between instances.

A green `/healthz` checks liveness. Configure `/api/ready` as the traffic gate. It checks the migration revision and seeded catalogue. Readiness does not depend on the model. Keep Groq disabled for initial staging. If live testing is approved, use `GENIE_PROVIDER_MODE=groq` and the ignored backend-only `GROQ_API_KEY`. Set the account-appropriate rate and daily token caps. To enable a separate estimated spending ceiling, set `GENIE_PROVIDER_BUDGET_NANOS` in nano-USD and both `GENIE_INPUT_PRICE_NANOS` and `GENIE_OUTPUT_PRICE_NANOS` in nano-USD per token. For example, a provider rate of $0.17 per million input tokens is 170 nano-USD per input token. Check the actual model and account before setting prices; the internal estimate cannot determine the provider invoice. [Groq model pricing](https://console.groq.com/docs/models) · [Groq rate limits](https://console.groq.com/docs/rate-limits)

Render documents free-service spin-down after 15 minutes idle and a roughly one-minute wake-up. That can exceed a browser commerce request or an independent client's timeout. Warm staging before demonstrations, measure a cold start separately, and verify required availability with Abhi before the submission window. Check that proxies pass `Authorization`, preserve exact `/mcp`, and stream SSE without buffering. Genie sends heartbeats every two seconds while waiting and uses a 45-second default turn limit. Restart recovery and provider reservations use PostgreSQL. [Render free service limits](https://render.com/docs/free)

## Vercel Next.js frontend

Set root directory `apps/web`, framework Next.js, Node major `24.x`, install command `npm ci --no-fund --no-audit`, and build command `npm run build`. Choose an environment allowed by Abhi. The app's authenticated Route Handler streams responses through the existing Node runtime and declares a maximum request duration of 150 seconds. Check the selected plan supports that duration. The production cookie flags use the explicit HTTPS web origin. Configure the exact same URL in Supabase Auth. [Vercel build settings](https://vercel.com/docs/builds/configure-a-build) · [Vercel function duration](https://vercel.com/docs/functions/configuring-functions/duration)

```dotenv
TWIGGY_SUPABASE_URL=https://PROJECT_REF.supabase.co
TWIGGY_SUPABASE_PUBLISHABLE_KEY=PROJECT_PUBLISHABLE_KEY
TWIGGY_WEB_ORIGIN=https://WEB_HOST
TWIGGY_BACKEND_ORIGIN=https://BACKEND_HOST
TWIGGY_PUBLIC_MCP_URL=https://BACKEND_HOST/mcp
```

## Hosted verification after approval

1. Run `curl --fail https://BACKEND_HOST/healthz` and `curl --fail https://BACKEND_HOST/api/ready`. Verify unauthenticated `/mcp` returns 401 and `/mcp/` returns 404. Check the public endpoint with an independent SDK client using a freshly issued evaluator token. Never print or save the bearer. [SDK workflow](p03-mcp.md)
2. In a disposable browser account, verify signup callback, restored session, cookie flags, Profile, menu/cart, and checkout. Verify an incorrect Origin is rejected. Check after idle and after a controlled backend restart.
3. Inspect SSE timing in a browser or independent client on the public origin. Verify heartbeats or turn events arrive incrementally, a cancellation ends the turn, and reconnect reflects authoritative state. With Groq disabled, ask Genie to show the cart, then attempt discovery and look for the explicit provider-disabled error. Use live cases only under a separate authorization.
4. Record the final commit, hosted CI URL, host URLs, runtime versions, and the independent test evidence. The local fixture results cannot establish hosted readiness or live provider quality.
