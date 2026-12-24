# pr-review

A skill for Claude Code and Gemini / Antigravity that reviews a pull request — **yours or someone else's** —
for **correctness** (logic, edge cases, data types and validation) and against
**Clean Code, SOLID, DRY and development best practices**, and reports
what is done well and what must be fixed, ending in an explicit verdict.
Optionally posts the review as a comment on the GitHub PR.

In review mode it reviews and reports: it never edits files, commits, or merges.
A separate **fix mode** applies the findings by ID, only when you ask for it
(or the project's `GEMINI.md`, `AGENTS.md`, `CLAUDE.md` or memory says to).

## How to use it

**1. Explicit slash command:**

```
/pr-review 42
/pr-review https://github.com/org/repo/pull/42
/pr-review 42 --en
/pr-review 42 --comment
/pr-review 42 --en --comment
```

**2. Natural language** — the assistant activates it from the skill description:

```
review this PR
revisá el PR 42
code review de estos cambios
is this branch ready to merge?
```

If no target is given, the skill asks which PR or branch to review.

### Flags

| Flag | Effect |
|---|---|
| `--es` / `-es` | Report in Spanish. **Default** when no language flag is given. |
| `--en` / `-en` | Report in English. |
| `--comment` | After showing the report, offer to post it on the GitHub PR. |

Without `--comment` the report stays in the terminal — nothing is posted.
With it, the skill shows you the exact comment body and the target PR
(repo, number, title, author) and **asks before posting**. It posts one plain
comment; it never opens a GitHub review with approve/request-changes — the
verdict is text, and approving a PR stays your call.

> Prerequisite for reviewing a GitHub PR: `gh` installed and authenticated
> (`gh auth status`). For a local branch or uncommitted work, plain `git` is
> enough.

## What it evaluates

| Axis | What it checks |
|---|---|
| **Correctness** (first) | Runs inputs through the change instead of judging whether it looks right: edge cases (empty, null, limits, off-by-one, odd text), duplicates, retries and concurrent requests, error paths that leave work half-done, logic errors, time zones and money, data types and validation that agree across layers |
| **Clean Code** | Intent-revealing names, single-purpose functions, nesting and cognitive complexity, comments that explain *why*, explicit error handling, dead code, code smells (with a catalog of when each one is a finding) |
| **SOLID** | One reason to change, extension over modification, contract-honoring implementations, cohesive interfaces, depending on abstractions across layers |
| **DRY** | Real duplication that must be extracted — distinguished from coincidental similarity |
| **Best practices** | Test coverage — and whether the key tests would actually fail with the behavior broken —, mocks and fakes that match the real contract, documents another system validates (a schema check is not acceptance; a sandbox run left pending is a finding), claims in the PR description backed by evidence, hardcoded values, secrets, security at trust boundaries (guard parity across sibling endpoints, static keys accepted by shared filters, revocation paths that outlive the credential, cookie-writing handlers without an origin check, limits on decoded size, objects fetched without checking their owner, user-controlled URLs, XML and deserialization defaults, unsigned or replayed webhooks, checks that fail open, dependencies whose defaults send data to the vendor), checks weakened to get to green (rules turned off, thresholds lowered, tests skipped), consistency with repo patterns, and what breaks after the merge: migrations, API and config compatibility, operability, performance, frontend states and accessibility, new dependencies and the support window of a pinned framework |

Before reading the diff it reads the repo's own conventions (`CLAUDE.md`,
`AGENTS.md`, `CONTRIBUTING.md`, QA docs) and the **linked issue**, and checks
each acceptance criterion against the change. A PR that says it closes an
issue with a criterion still unmet gets a finding. It also checks whether CI
actually runs the test suite on PRs (if not, the review runs it and says so)
and whether the change reverses a rule an earlier, closed issue recorded.

Checklists say where to look, not what to report: every finding still needs
`file:line` and a concrete consequence.

## Output

The report opens with one line, the verdict and the count per severity
(`**Veredicto: APROBADO** · 0 bloqueantes · 0 importantes · 1 menor`), and
the full verdict still closes it.

```
## ✅ Lo que está bien
- [archivo:línea] — qué decisión concreta está bien resuelta y por qué

## ⚠️ Debe corregirse
- **H1** [BLOQUEANTE] [archivo:línea] — el defecto, su consecuencia, y el cambio que lo resuelve. *Lo demuestra:* el test que falla mientras exista.
- **H2** [IMPORTANTE] [archivo:línea] — ídem
- **H3** [MENOR] [archivo:línea] — ídem

## 📌 Seguimiento          (opcional)
- [archivo:línea] — mejora real fuera del alcance de esta PR; no cuenta para el veredicto

## 🔬 Verificación
- Suites ejecutadas y conteos, mutación hecha y test en rojo, entradas trazadas, reproducciones, archivos del radio de acción abiertos — o «no hecho: motivo»

## Veredicto
APROBADO | APROBADO CON CAMBIOS | REQUIERE CORRECCIONES
```

With `--en`, the same sections come back as *What's done well* / *Must be
fixed* / *Follow-ups* / *Verdict*, with IDs `F1`, `F2`…

**Finding IDs** stay stable across reviews, so "fix H2" means one thing and
the next review can report H2 as resolved.

### Re-review mode

When the PR was already reviewed (earlier in the conversation, or in a
previous review comment), the report opens with a **previous findings** table
— each ID resolved, partial or dropped, with evidence — and then reviews
only the commits added since. A fix that introduces a new problem gets a new
ID. "Resolved" needs evidence, not the commit message's word for it.

On large diffs (roughly 15+ files) the review goes layer by layer and ends
with `Archivos revisados: N/N`, so a skipped file is visible.

### Fix mode

After a review, "fix H2" or "CORRIGE" applies the findings. It works by ID:
for each one it writes (or runs) the test that fails while the defect exists,
watches it fail, fixes it, runs the suites the change can affect, breaks the
code once on purpose to confirm the new test goes red, commits on the PR's
branch (pushing only to a branch that is yours or whose owner allowed it),
updates the numbers in the PR body and reports a re-review table with
evidence. It never makes a finding go away by weakening a test, and it never
merges. If your project's `GEMINI.md`, `AGENTS.md`, `CLAUDE.md` or memory already authorizes fixing
findings before merge, it does not ask first.

### Your own PRs, and small ones

- **When the reviewer wrote the code** (same session), the report says so and
  the review includes at least one check the author did not run while
  implementing — reproduce a criterion against the real system, or repeat a
  mutation by hand. The PR's own numbers are claims like anyone else's.
- **Issue criteria** say whether each one was *reproduced* by the reviewer or
  is *per the PR*.
- **Small, config-only changes** (compose, `.env.example`, CI, docs) use a
  short report, and the effort goes into running the change.

| `--es` | `--en` | Meaning | Verdict |
|---|---|---|---|
| `BLOQUEANTE` | `BLOCKER` | Breaks correctness, security, or data integrity | `REQUIERE CORRECCIONES` / `CHANGES REQUIRED` |
| `IMPORTANTE` | `IMPORTANT` | Real defect or design problem | `APROBADO CON CAMBIOS` / `APPROVED WITH CHANGES` |
| `MENOR` | `MINOR` | Worth improving, does not block | `APROBADO` / `APPROVED` |

## Design rules

- **The bar is strict.** A verified defect in correctness, security or data
  integrity is a blocker by default; when in doubt between two severities in
  those areas, the higher one wins. `APROBADO` requires the reviewer to have
  run the suites, mutated the key test and opened every file in the change's
  blast radius (table writers, sibling endpoints, callers) — the report has a
  **Verificación** section that shows it, and a review built on reading
  alone cannot approve.
- **Every finding cites `file:line` and a concrete consequence.** A finding that
  cannot be grounded that way is not reported.
- **Zero findings is a valid result** — the skill never invents defects to fill
  the corrections section.
- **"Lo que está bien" cites real decisions from the diff**, never generic
  praise. If there is nothing notable, it says so.
- **Uncertain findings are marked `[POSIBLE]` / `[POSSIBLE]`** with what could
  not be verified.
- **Same standard regardless of authorship** — your own PR gets the same
  scrutiny as a stranger's, and a third party's gets the same fairness as
  yours. Comments address the change, never the person.
- **Nothing is published without `--comment` and your explicit confirmation.**
- **Review mode never changes files.** Fix mode does, on request, and never
  merges.
- **Prefer running over reading**: a claim that is cheap to execute (a `curl`,
  a container with the setting, one test file) is executed, not inferred.

## Files

- [`SKILL.md`](./SKILL.md) — the full skill definition (the authoritative spec).
  It says which reference to read and when; a review reads only the
  references whose trigger matches the diff or the mode.
- [`references/re-review.md`](./references/re-review.md) — re-review mode:
  previous findings by ID, new commits only.
- [`references/modes.md`](./references/modes.md) — reviewing code you wrote
  yourself, and the short form for small, config-only changes.
- [`references/posting.md`](./references/posting.md) — posting the report on
  the PR with `--comment`.
- [`references/fix-mode.md`](./references/fix-mode.md) — applying findings by ID.
- [`references/output-en.md`](./references/output-en.md) — the report template
  in English (`--en`).
- [`references/growing.md`](./references/growing.md) — where a new lesson goes.
- [`references/case-studies.md`](./references/case-studies.md) — finding
  patterns learned from real reviews, independent of language: state saves
  guarded only for some states, exceptions after the point of no return,
  precision that narrows along a signed value's path, whole-row saves,
  guards applied to one endpoint but not its siblings, revocation paths that
  depend on the credential being revoked, dependencies whose defaults phone
  the vendor, limits on the compressed form, and more.
- [`references/language-idioms.md`](./references/language-idioms.md) —
  pitfalls per language or framework (Go, Python, TypeScript/Next.js,
  Java/Spring/PostgreSQL), including API types against a serializer that
  omits nulls, pages that freeze an environment variable at build time,
  login CSRF in cookie-writing route handlers, `NUMERIC` columns narrower
  than the domain, FreeMarker number formats, whole-row upserts and SDK
  exception hierarchies.
- [`references/code-smells.md`](./references/code-smells.md) — smells with
  when each one is a finding and when it is only taste.
- [`references/production-readiness.md`](./references/production-readiness.md)
  — what breaks after the merge: migrations, compatibility, configuration (a
  setting that reaches only some of its readers, features dark until a flag),
  documents and contracts another system validates (sandbox runs left pending),
  security boundaries, operability (including dev adapters that log one-time
  links and retry caps a catch-all bypasses), performance, frontend,
  dependencies (default egress, support window of a pinned framework line,
  git dependencies with install-time builds).

## Installation

Symlink the skill into your personal skills directory so repo edits apply
immediately:

**Claude Code:**
```bash
mkdir -p ~/.claude/skills
ln -snf "$(pwd)/pr-review" ~/.claude/skills/pr-review
```

**Gemini / Antigravity:**
```bash
mkdir -p ~/.gemini/skills
ln -snf "$(pwd)/pr-review" ~/.gemini/skills/pr-review
```

Or install all skills at once using `./scripts/instalar-skills.sh --all`.
Then start a new session in Claude Code or Gemini/Antigravity and use `/pr-review`.
