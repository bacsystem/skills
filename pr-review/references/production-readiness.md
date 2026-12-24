# Production readiness

What breaks **after** the merge, checked under the best-practices axis of
`SKILL.md`. Only check the sections the diff actually touches — a PR with no
migration has nothing to report under migrations. Every finding still needs
`file:line` and the concrete consequence in production.

---

## Database migrations

- **Locks on a live table.** Adding a column with a volatile default,
  changing a type, adding a `NOT NULL` without a default, or creating an
  index without the engine's concurrent option can lock a large table for
  the whole migration. Check the table's expected size.
- **Backfills.** A data update over a whole table inside the same
  transaction as the schema change holds locks and can time out the deploy.
  Large backfills belong in batches.
- **Order of deploy.** Code that reads a new column must not run before the
  migration that adds it; code that stops writing a column must ship before
  the migration that drops it. Check whether the PR assumes an order the
  deploy doesn't guarantee.
- **Constraints that existing data violates.** A new `UNIQUE`, `CHECK` or
  `NOT NULL` fails on production data that the test database doesn't have.
- **Rollback.** If the migration can't be undone, the PR should say what
  happens if the release has to be reverted.
- **Edited migrations.** Changing a migration that already ran elsewhere
  breaks checksums or leaves environments in different states. New changes
  go in a new migration.
- **Rename or drop in one step.** During a rolling deploy the previous version
  still runs against the new schema, and a rollback of the code meets it too:
  a column renamed or dropped in the same release breaks both. Expand →
  migrate → contract, across releases.
- **Forward-only.** Most tools have no undo (or it is not used in production);
  a rollback is a new forward migration. A PR whose rollback plan is "revert the
  migration" has no plan.
- **A concurrent index inside a transaction.** `CREATE INDEX CONCURRENTLY`
  fails inside a transaction block, and many tools wrap every script in one.
  Check that the script is marked to run outside a transaction the way the tool
  allows.
- **Schema change and large backfill in the same migration**: split them, so a
  slow backfill does not hold the DDL lock or fail the whole deploy.

## API and data compatibility

- **Renamed or removed fields, changed types, new required fields** in a
  request or response break existing clients — the frontend in the same repo,
  mobile apps on old versions, third-party integrators.
- **Changed error codes or status codes** break clients that branch on them.
- **Changed defaults** (a flag that was on is now off, a page size, a sort
  order) change behavior for everyone who relied on the old one without
  saying so.
- **Stored data in an old shape** — serialized JSON, cached values, queued
  messages, tokens already issued — must still be readable by the new code.
- **Casing and serialization**: a naming-strategy change (camelCase ↔
  snake_case) or a documented schema that differs from what is actually
  serialized.
- **Review the contract artifact's diff first.** When the PR changes a
  committed OpenAPI or schema file, read that diff before the code: required,
  nullable, enum values and error responses per schema. A field that keeps its
  name and type but changes meaning (an amount now with tax, a date now in UTC)
  breaks clients while everything still compiles. Check the alternate paths
  too (sandbox or mock mode, each error, empty lists), not only the happy one.
- **Rollback and compatibility window.** A PR with a migration, a breaking
  interface or an auth change says how it is rolled back, how long old and new
  clients coexist, and which effects cannot be undone. Silence on that is
  IMPORTANT. A compatibility shim, temporary flag or half-done migration the
  diff leaves behind has a follow-up issue linked in the PR; without one, it is
  MINOR.

## Documents another system validates

Also the procedure for *contracts owned by an external system* (axis 5 of
`SKILL.md`): when the change decides a code, a field, an element order or a
rule that another system enforces:

1. Compare the choice with the repo's own notes on that system (a spec
   excerpt, a rules table, an earlier case). A contradiction is a finding
   even when the PR cites a source: the notes may be the newer reading.
2. If the PR's own plan leaves "try it against the real or sandbox system"
   pending, that is an `IMPORTANTE` / `IMPORTANT` finding whenever the change
   alters what is sent — not a pending item to accept. Unit tests and a local
   schema check cannot show the receiver accepts it. If the repo already has
   a harness for that system (a sandbox suite, a script), run it or say why
   you could not. Only a doc-only or purely internal change may leave it
   pending.
3. The finding closes in one of two ways: the run happens and its result is
   in the PR (the sandbox's answer, the evidence files), or the owner decides
   in writing to ship the change without it and the change stays dark — off
   behind a flag, or not sent yet. A re-review marks it resolved only with
   one of those two, never with "the author says it works".

- **Local validation is not acceptance.** A schema check or unit test shows
  the shape; the receiver (tax authority, gateway, partner API) also applies
  business rules the schema never sees. Run its sandbox, or read its rules,
  for every field the diff changes.
- **Unlisted fields.** If the receiver's rules do not mention a field, do not
  assume it is tolerated: the amounts that depend on it may be checked as if
  it were absent.
- **Dated rules.** A change announced for a future date is not a reason to
  switch early or late without checking what the sandbox and production
  accept today; the notes in the repo may already say.
- **A rejection after the number is taken.** If the document consumes a
  sequence number or a quota before the receiver answers, a rejection leaves
  a gap or a stuck record: say what happens next.

## Configuration

- **New environment variables** are documented (README, `.env.example`,
  deploy docs) with what they do.
- **Safe default.** Missing configuration must fail safe: closed, not open;
  disabled, not trusted. A security setting whose default trusts everything
  is a finding.
- **A setting read by several services reaches all of them.** The same
  variable (a registration switch, a feature flag, a base URL) is consumed by
  the backend and the frontend; the orchestration file passes it to one and
  forgets the other, which falls back to its own default — often the closed
  one in a production image. List every consumer (`grep` for the name), check
  each environment definition (compose, platform docs, CI), and confirm in the
  running container's environment.
- **Dark until switched on.** A feature that does nothing until a flag is
  turned on or a data load finishes should say so in the PR: what the user
  sees in the meantime (an error, an empty state, the old behavior), and which
  must be deployed first.
- **Fail loudly at startup** when a required value is missing or invalid,
  not on the first request that needs it.
- **No production values in code**: URLs, credentials, feature flags that
  only make sense in one environment.

## Security boundaries

- **Guard parity across siblings.** A credential-strength rule (session
  only, human only, second factor) applied to one endpoint of a resource and
  not to its siblings with the same blast radius (see `case-studies.md`, *A
  rule the code states for one endpoint*).
- **Static keys inherit every new admin endpoint.** When a shared filter
  accepts an operations key alongside human admin sessions, each new
  privileged endpoint should say whether the key may call it; creating
  administrators, suspending accounts or editing outbound mail templates with
  an identity-less key leaves no one in the audit trail.
- **Revocation must not depend on what it revokes.** Logout, "revoke all",
  rotate: callable with the short-lived credential expired. Reuse of a
  rotated refresh token revokes its family, with a test on the side effect.
- **Cookie-writing handlers check the request's origin** (`Sec-Fetch-Site`,
  `Origin`, strict `Content-Type`); `SameSite=Lax` alone does not prevent
  login CSRF.
- **Limits on decoded size, not only on bytes received** — images, archives,
  JSON arrays — before the decode happens (see `case-studies.md`, *A limit on
  the compressed form*).
- **Rate limit on new expensive or unauthenticated endpoints.** A new login,
  password reset, OTP check, search, or PDF/report generation endpoint sits
  behind the repo's rate limit or quota, with a test that sees the 429.
  Without it a credential becomes guessable, or one caller degrades every
  tenant.
- **Security headers exist at all.** A diff that adds a page with a token in
  the URL, an embedded third-party widget or an admin screen depends on
  `Referrer-Policy`, CSP/`frame-ancestors` and HSTS being set somewhere; if
  the app sets none, that is the finding, not the page.
- **An object looked up by id alone (IDOR).** A path, query or body id reaches
  `findById` and nothing ties the row to the caller's user or tenant: being
  logged in is not being the owner. Check every verb and the nested ids (a
  parent that is the caller's, a child that is not), and any row-level
  policy that already covers it. The test uses a second user or tenant and
  sees the rejection on read, update and delete, with the row unchanged.
- **A URL or host the user controls (SSRF)**: callback URLs, import by link,
  image proxies, PDF renderers that load remote content. Prefer a fixed list
  of hosts. When any host must be allowed: only the needed schemes; private,
  loopback, link-local (cloud metadata lives at `169.254.169.254`) and
  unspecified addresses rejected, in IPv4, IPv6 and IPv4 written as IPv6
  (`::ffff:10.0.0.1`); the check made on the address actually connected to,
  since a name can resolve differently the second time; and repeated on every
  redirect, with credentials dropped when the origin changes. `0.0.0.0` and
  `::` can reach services on the same host and pass helpers that only ask for
  private or loopback (Go's `IsPrivate`, `IsLoopback`). Tests: an internal
  address, `0.0.0.0`, and a public URL that redirects to an internal one.
- **XML from outside parsed with default settings (XXE).** Many parsers,
  Java's `DocumentBuilderFactory`, `SAXParserFactory` and `XMLInputFactory`
  among them, resolve external entities unless told not to: a document can
  read server files or call internal hosts. Look for DTDs disabled
  (`disallow-doctype-decl`, or `SUPPORT_DTD` off) in the factory that parses
  it, including schema validation and transforms. Some parsers never resolve
  them (Go's `encoding/xml`): check the default before reporting. The test
  sends a `DOCTYPE` with an external entity and sees it rejected or left
  unresolved.
- **Untrusted data that chooses the type to build.** Java `ObjectInputStream`,
  Jackson default typing or `@JsonTypeInfo(use = Id.CLASS)`, Python `pickle`
  or `yaml.load` with an unsafe loader, over a request, a queue, a cache or
  an uploaded file, can run code. It should be a data-only format into a
  known type, or a closed list of subtypes. The test sends a type outside the
  list.
- **Inbound webhooks prove who sent them, once.** The signature is computed
  over the raw bytes received (re-serialized JSON does not match), compared
  in constant time and checked before any effect; a signed timestamp, if the
  provider sends one, has a tolerance; and the event id is stored under a
  unique constraint, because providers redeliver. Tests: an altered body, an
  old timestamp, and the same event twice with a single effect.
- **A check that fails must deny.** An exception, a timeout or a missing value
  inside an authorization, signature, quota or license check must not end in
  "allowed": a `catch` that returns `true` or calls the next handler, an
  empty role list read as unrestricted, a secret that is unset and skips the
  verification. The test makes the dependency fail and sees the rejection.
  Failing open on purpose (a rate limiter whose store is down) needs the
  reason written down and a metric.

The rules from *An object looked up by id alone* on are adapted in part from
the `security-reviewer` agent and the `agent-security-hardening` skill of
[affaan-m/ECC](https://github.com/affaan-m/ECC) (MIT License).

## Agent and CI configuration

A diff to `.claude/`, `.gemini/`, `.agents/` (settings, hooks, agents, MCP servers) or to
`.github/workflows/` is executable configuration and is reviewed like code:

- **Permission allowlists that widen** (a new `Bash(*)`-style rule, a tool
  allowed without a prompt) — say what it now lets run unattended.
- **Hooks that execute** on every tool call or session event: what they run,
  whether they write files, whether they call the network.
- **Unpinned sources**: an MCP server started with `npx -y <pkg>` without a
  version, a GitHub Action referenced by a branch instead of a tag or SHA.
- **Agent prompts that read untrusted text** (PR bodies, issues, web pages)
  without the rule that such text is data, not instructions.
- **Workflows without minimal `permissions:`**, or that run code from a fork's
  pull request with the repo's secrets (`pull_request_target` plus a checkout
  of the PR head).

## Operability

- **Swallowed errors.** A `catch` that turns a failure into `false`, `null`
  or a default leaves nobody able to tell why it failed. It needs a log, a
  metric or a signal the user can act on — or a comment explaining why
  silence is correct.
- **Logs that leak.** Tokens, passwords, API keys, full card numbers or
  personal data in log lines or error messages returned to clients. The
  quiet variant is a *development or no-op adapter* that logs the whole
  message the real adapter would have sent (an email body with a one-time
  reset or invitation link): the link is a credential, and the adapter is the
  default when the real one is not configured.
- **Retry caps that a catch-all bypasses.** A worker whose typed failures go
  through `retryOrGiveUp` but whose `catch (Exception)` reschedules directly
  retries an unexpected failure forever — and repeats the external call with
  it.
- **Enough context to diagnose.** An error log without the identifier of the
  thing that failed (request, entity, tenant) can't be traced.
- **Retries and timeouts.** Calls to external services have a timeout;
  retries are bounded and safe to repeat (idempotent) or protected against
  duplicates.

## Performance visible in a diff

- **N+1 queries**: a query inside a loop over the results of another query,
  including lazy-loaded relations touched in a loop or a template.
- **Unbounded result sets**: a list endpoint or query without a limit or
  pagination, a "load all then filter in memory".
- **Missing index** for a new filter, sort or join column on a table that
  grows.
- **Work while holding a lock or a transaction**: network calls, file I/O or
  heavy computation inside a transaction that holds row locks.
- **Hot-path waste**: compiling a regex, building a formatter or opening a
  connection on every call in a path that runs per request.

Only report what the diff makes measurably worse; no speculative
micro-optimizations.

## Frontend

- **States**: loading, empty and error states exist and are distinguishable;
  a failed request does not leave a spinner or a disabled button forever.
- **Double submit**: a form that creates something can't be sent twice by a
  double click or a retry.
- **Accessibility**: inputs have labels, errors are announced and tied to
  their field, interactive elements have the right role (a link that
  navigates is a link, a button that acts is a button), focus is visible
  and lands somewhere sensible after a dialog closes.
- **Sensitive data in the browser**: secrets or tokens in client bundles,
  `localStorage`, URLs or responses that a cache can keep (`Cache-Control`).
- **Server/client boundaries** of the framework (see
  `language-idioms.md`).

## Dependencies

- **Justified**: the new dependency does something the platform or an
  existing dependency doesn't already do.
- **Maintained and trusted**: recent releases, known publisher, not a
  typo-squatted name.
- **License** compatible with the project's.
- **Pinned** the way the repo pins its other dependencies, with the lockfile
  updated in the same PR.
- **Size** for frontend dependencies: what it adds to the bundle of the pages
  that import it.
- **Default egress.** What the dependency sends where, before any
  configuration: a vendor proxy for "try it" requests, fonts or scripts from
  the vendor's CDN, telemetry. Read the defaults in the installed bundle, not
  the README; `localhost` is often exempted, so a local run proves nothing
  (see `case-studies.md`, *A dependency whose default sends your data to the
  vendor*).
- **Support window of a pinned framework line.** A PR that pins or bumps the
  framework (Spring Boot, Next.js, Django…) states when that line's security
  support ends; a line past its end does not receive fixes for the embedded
  server or the components it bundles, and the repo should have a way to
  notice (Dependabot/Renovate, an audit step in CI).
- **A git dependency with an install-time build.** `github:org/repo#tag`
  pinned by commit in the lockfile but without `integrity`, whose `prepare`
  script installs its own devDependencies with scripts enabled on every
  `npm ci`, widens the build's trust boundary beyond the lockfile.

---

<!--
Template for the next entry — add under the section it belongs to, or a new
section if none fits. Keep it generalized: what broke, how to spot it in a
diff, the consequence.

- **<pattern>.** <what to look for and what breaks in production>
-->
