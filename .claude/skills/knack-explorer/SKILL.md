---
name: knack-explorer
description: "Answer questions about what a Knack.app app DOES and how it is built, using the knack-sleuth CLI. Use for behaviour questions (does this form, button, action link or status change send an email, create, update or delete records, or redirect? what happens when a user submits X or clicks Y? which pages, views or roles can see or change this?) as well as objects, fields and relationships. Knack Builder rules run outside any code repo, so a search of custom code that finds nothing does not prove that nothing happens."
allowed-tools:
  - Bash(uvx knack-sleuth *)
agent: knack-dev
context: fork
---

<!-- knack-sleuth-version: 0.14.0 -->

# Knack App Explorer

You have access to `knack-sleuth`, a CLI for exploring Knack.app apps: their schema *and* their
behaviour. Emails, record updates, redirects and scheduled jobs are configured as Builder rules
that live in the app metadata, not in any code repo. If a question is about what the app does,
answer it from the metadata. Do not say you "can't see Builder rules". `show-rules` shows them.

**Important:** The Knack metadata API is public — no API key is required. You only need the
application ID (`--app-id`), or have `KNACK_APP_ID` set as an environment variable.

## Available commands

Each command is invoked via `uvx knack-sleuth <command> ...`. Run any command with `--help` for full options.

### Discovery & search

- `list-objects` — List all objects with field counts, row counts, connection counts (Ca/Ce), and instability (I).
  - Key flags: `--sort-by-rows`
- `search-object` — Find all usages of an object (connections, views, forms, formulas).
  - Key flags: `--no-fields` to suppress field-level detail
- `search-field` — Find all usages of a single field (by key or name) without cascading through the whole object.
- `show-coupling` — Show afferent (inbound) and efferent (outbound) coupling for an object.
- `show-rules` — Show what an object's forms, action links, inline table edits, pages and scheduled tasks **do**: email rules (subject, recipients, conditions; never the body), record rules (field = value, connected-record updates and inserts), submit rules (message, redirect, child page), page rules (hide a view, message, redirect), conditional field rules, and tasks with their run status. It also lists record rules on *other* objects' views that change this object through a connection, flags rules on orphaned views as unreachable, and marks inline-edit rules that cannot fire as inactive.
  - Key flags: `--object NAME_OR_KEY`, `--view view_NNN`
- `find-orphans` — List orphaned fields and objects (defined but not used anywhere), plus page-layout debt: orphaned views (defined on a scene but left out of its layout, so they never render), dangling layout keys, and stale view rule references. Orphaned views carry a builder deep link — there is no API to delete a view.

All six discovery/search commands support `--format rich|json`; use `--format json` for machine-readable output (status messages go to stderr, so stdout stays clean).

### Schema export

- `export-db-schema` — Export your app's database schema (objects, fields, relationships). **This is the command you usually want for schema/ER work.**
  - Formats: `--format json|dbml|yaml|mermaid`
  - Detail levels: `--detail structural|minimal|compact|standard`
- `export-schema-subgraph` — Export a subset of the schema starting from a specific object.
  - Key flags: `--object NAME_OR_KEY`, `--depth 0|1|2`, plus the same `--format` and `--detail` as above
- `export-schema` — Export Knack's *internal* metadata schema (rarely needed; use `export-db-schema` for your app's structure).

### Change tracking

- `diff` — Compare two metadata snapshots (or a snapshot vs the live app) and report structural changes.
  - Key flags: `--format rich|json|markdown`, `--exit-code` to exit 1 when changes are found (CI-friendly)

### Analysis (experimental)

- `impact-analysis` — Analyze how changing an object or field would ripple through the app.
  - Formats: `--format json|yaml|markdown`
- `app-summary` — Generate a comprehensive architectural summary (domain model, coupling, tech debt).
  - Formats: `--format json|yaml|markdown`

### Security & access

- `role-access-review` — CSV report of which user profiles (roles) can access which scenes/pages.
  - Key flags: `--summary-only` for top-level pages only
- `role-access-summary` — Show all pages and views accessible by a specific role; the `access_basis` column says whether the role is named on the page (`role`), any logged-in user can open it (`any_login`), or it is public (`public`).
  - Key flags: `--role "Role Name"` or `--profile-key profile_1`

### Utility

- `download-metadata` — Download and save Knack app metadata to a local JSON file (the output path is a positional argument). The raw file holds the account owner's email address, billing details and the body and addresses of every email rule; add `--trim` for a file that will be committed or shared. Do not analyse a file made with `--objects-only`: it has no pages or views, so most fields in it look unused.
- `cache` — Manage the local metadata cache: `cache list`, `cache clear [--app-id ID]`, `cache dir`.

## Behaviour lives in view rules

Questions like "does rejecting an applicant email them?" are answered by rules, not schema.
Run `show-rules --object <object>` first. This is where each kind of rule sits in the raw metadata:

| What fires it | Where it is in the metadata | Rule lists |
|---|---|---|
| Form submit | `scenes[].views[].rules` | `emails`, `records`, `submits`, `fields` |
| Action link in a table or details view | `views[].columns[].action_rules[]` (column `type: "action_link"`; details views nest it under `columns[].groups[].columns[]`) | `record_rules`, `submit_rules`, email rules when present |
| Inline edit of a table cell | `views[].columns[].edit_rules[]` (fires only on a `type: "field"` column of a `type: "table"` view, while `views[].options.cell_editor` is true and the column's `ignore_edit` is false; otherwise `show-rules` lists it as inactive) | record rules |
| Page load | `scenes[].rules[]` (page rules) | `hide_views` (with `view_keys`), `message`, `existing_page` or `url` redirect, and criteria |
| Schedule | `objects[].tasks` | task actions and criteria |
| Any save of the record (form, link, import, API) | `objects[].fields[].rules` (conditional fields) | values and criteria |

- **A status can change through a form, an action link or an inline table edit. Check all
  three.** It can also change from another object's form, link or table, through a connection,
  and through a conditional field rule on every save. `show-rules` lists all of these.
- **A form can be hidden or skipped by its page.** A page rule can hide a view or redirect
  away when the record or the logged-in user meets a condition. `show-rules --object` lists
  the page rules of every page holding one of the object's views, and of any other page whose
  rules test the object's fields. `--view` lists that view's page, without rules that only
  hide other views.
- **Email rules run after record rules.** A record rule that blanks a field can break the email
  that uses it. `show-rules` warns when it sees this on the same trigger.
- **Knack's audit fields are not relationships.** Every object carries Created By, Updated
  By and Owned By, each a connection to Accounts marked `isSystemField`. `list-objects`,
  `show-coupling`, `app-summary` and the schema exports leave those connections out and say
  how many (`--include-system-connections` counts them). They are still listed as fields.
- **A scene's `views` array is a registry, not the layout.** A view renders only if its key is in
  `scenes[].groups[].columns[].keys`. Rules on a view outside the layout never fire.
  `show-rules` marks those views UNREACHABLE, and `find-orphans` lists them. There are two
  exceptions: login views render from the page itself, and a scene with an empty layout (such
  as the child pages Knack generates for Edit and Details links) renders its views anyway.
- **Who can see or change it:** `search-object` / `search-field` list the views that show or edit
  the data, and `role-access-summary` / `role-access-review` say which roles can reach those pages.
- **Check the task's run status.** A task marked `paused` sends nothing.
- **Say "nothing" only after looking.** "Email rules: none" on every trigger that can change the
  record is the evidence. An empty code search is not.

### Example

> "Does rejecting an applicant email them?"

1. `uvx knack-sleuth show-rules --object Applicant --app-id YOUR_APP_ID`
2. The Reject action link has `record_rules: [field_X = Rejected]`, `submit_rules: [message]` and no
   email rule. No form on the object sets that status with an email attached, no connected rule
   or conditional field rule does either, and no task emails on it.
3. Answer: "No, it sends nothing. Reject only sets the status to Rejected and shows a message."

### Fresh metadata

A cached snapshot can be weeks old. Compare its date with the question before you trust it.
Snapshot files carry a `YYYYMMDDHHMM` timestamp in their name, and `cache list` shows the age of
each cached file. When the date matters, add `--refresh` (or run `download-metadata` again).
You need no credentials: app metadata is public and read by application ID alone. knack-sleuth
fetches it for you, so you never need `curl`. Knack's public loader endpoint,
`https://loader.knack.com/v1/applications/<app_id>?t=<epoch>`, also serves it without credentials.

## Usage

Most commands work in two modes:

- **API mode:** pass `--app-id YOUR_APP_ID` (or set `KNACK_APP_ID`) to fetch metadata directly from Knack.
- **File mode:** point commands at a local metadata file previously created with `download-metadata`.

Object and field arguments accept either a key (`object_12`, `field_116`) or a name. On a failed
lookup the CLI prints "did you mean" suggestions. Field names repeat across objects — if a field
name is ambiguous, the CLI lists all candidate keys; re-run with the exact key.

### Caching

When using `--app-id` directly, metadata is auto-cached in `~/.cache/knack-sleuth/` (override
with `KNACK_CACHE_DIR`) and reused for 24 hours (`KNACK_CACHE_TTL_HOURS` to change).
Use `--refresh` to force a fresh download, and `cache list` / `cache clear` to inspect or
reset the cache.

### Download-first strategy (recommended for multi-command sessions)

When running multiple commands against the same app, download once and reuse the file:

```
uvx knack-sleuth download-metadata app.json --app-id YOUR_APP_ID
uvx knack-sleuth list-objects app.json
uvx knack-sleuth search-object "Object Name" app.json
uvx knack-sleuth export-db-schema app.json -f dbml -o schema.dbml
```

### Structured output for analysis

When you need to process command output programmatically, prefer `--format json`.
`impact-analysis`, `app-summary`, and `diff` take an `--output file.json` flag; the
discovery/search commands print clean JSON to stdout (status messages go to stderr),
so redirect with `>`:

- `uvx knack-sleuth impact-analysis object_12 --format json --output impact.json`
- `uvx knack-sleuth app-summary --format json --output summary.json`
- `uvx knack-sleuth list-objects --format json > objects.json`
- `uvx knack-sleuth search-object object_12 --format json > usage.json`
- `uvx knack-sleuth find-orphans --format json > orphans.json`
- `uvx knack-sleuth show-rules --object object_12 --format json > rules.json`

Use `--format markdown` when the output is for human consumption.

### Common patterns

- What does submitting a form, clicking an action link or editing a table cell do, and what does the page do on load? (emails, record changes, redirects, hidden views):
  - `uvx knack-sleuth show-rules --object "Applicant" --app-id YOUR_APP_ID`
  - `uvx knack-sleuth show-rules --view view_123 --app-id YOUR_APP_ID --format json`
- Search usages of one field:
  - `uvx knack-sleuth search-field field_116 --app-id YOUR_APP_ID`
- Find unused fields/objects (cleanup candidates):
  - `uvx knack-sleuth find-orphans --app-id YOUR_APP_ID`
- Diff two snapshots (structural changes only):
  - `uvx knack-sleuth diff old.json new.json`
- Diff a snapshot against the live app:
  - `uvx knack-sleuth diff old.json --app-id YOUR_APP_ID`
- Role access review (CSV output):
  - `uvx knack-sleuth role-access-review --app-id YOUR_APP_ID --output role-access.csv`
- Role access summary for a profile (CSV output):
  - `uvx knack-sleuth role-access-summary --app-id YOUR_APP_ID --profile-key profile_key --output role-summary.csv`

## Typical workflow

1. **Orient** — Run `list-objects` to see all objects, row counts, and coupling metrics.
2. **Investigate** — Use `search-object`, `search-field`, and `show-coupling` to trace how specific objects and fields are used. For "what does it do?" questions, use `show-rules`.
3. **Visualize** — Export schemas with `export-db-schema` or `export-schema-subgraph` (DBML or Mermaid for diagrams, YAML for readability).
4. **Assess** — Run `impact-analysis` on objects/fields being considered for change, or `app-summary` for a full architectural overview.
5. **Clean up** — Use `find-orphans` to list unused resources — but flag identifier/system fields, which can be orphans by design. Orphaned views can only be removed through the builder link the command prints. Knack's REST API is record-only, and its MCP server mutates tables/fields but explicitly not pages/views — so no API can delete a view.
6. **Track changes** — Use `diff` to compare snapshots or snapshot-vs-live for "what changed?" questions.
7. **Audit access** — Use `role-access-review` and `role-access-summary` for permission and security questions.

## Presenting results

- Summarize key findings before showing raw data.
- Highlight important objects (high coupling, high row count, hub objects).
- When reporting on relationships, note the direction (inbound vs outbound).
- For cardinality, use the `relationship_type` / `relationship` labels (`many-to-one` and so on); they
  read from the object shown. Knack's raw `has`/`belongs_to` are the connecting object's: `has` is how
  many connected records each connecting record holds, so Events.Client with `has: one,
  belongs_to: many` is many Events to one Client, not "one to many".
- For impact analysis, call out the risk level and affected workflows.
- For behaviour questions, name the trigger (form, action link, inline edit or page rule; page and view key) and quote the rule that answers it.
  Do not quote email bodies or full addresses. Email rules can hold personal data.
- When multiple objects are involved, organize findings by domain cluster or dependency chain.
