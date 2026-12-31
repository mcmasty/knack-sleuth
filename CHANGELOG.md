# Changelog

## Unreleased

### Fixed

- `diff` reports changes inside a view (#90). It names the columns, details fields and form
  inputs added, removed or moved, and lists the other settings that changed, such as
  `source` or `rules`. It used to compare only a view's name and type, and said nothing
  changed. `--exit-code` now exits 1 for these changes too. What `--trim` removes from a
  snapshot is neither reported nor printed when you compare it with a full one.

## 0.15.0

### Changed

- `find-orphans` and `app-summary` are much faster on large apps. Field usages are
  collected for the whole app in one pass, where each field used to rescan every view and
  object. Results are the same.
- `KnackSleuth` builds its usage indexes on first use, so `show-rules` no longer pays for
  indexes it does not read. Change the metadata before creating a `KnackSleuth`, not
  after.
- An unknown `--format` for `impact-analysis` and `app-summary` now lists the valid ones,
  worded as in the other commands.

### Added

- Library: `KnackObject` gains the properties `inbound`, `outbound` and
  `connection_count`, which also work for an object with no connections block.

### Fixed

- Library: `filter_app_to_subgraph` removed connections from the application passed to it.
  It now leaves the original as it was. The result shares what the filter does not touch
  (scenes, counts, fields) with the original, so copy it before editing those.
- `export-db-schema --format mermaid` decodes every HTML entity in a field description, not
  only the six most common, and no longer fails on a field whose `meta` is not an object.

## 0.14.0

### Added

- `download-metadata --trim` saves a snapshot meant for a repository. The raw export
  carries the account that owns the app (the builder user's email address and utility key,
  billing status, plan limits and storage buckets) and the body, sender and addresses of
  every email rule.
  - `--trim` keeps the application's id, name, slug, description, home scene, objects,
    scenes and record counts, plus the account slug and the app's time zone. It works from
    a list of keys to keep, so a block Knack adds later is dropped too.
  - In each email rule the body and the sender's name are replaced by the field references
    they made. The subject stays. A key the trimmer does not know is treated as text, so
    an unfamiliar shape is trimmed, not kept.
  - An email address keeps only its domain, wherever it is in objects and scenes.
  - Keys are written sorted and the text is ASCII, so the same metadata always gives the
    same file on any system.
  - Every command finds the same things in a trimmed file. Sorted keys change the order of
    some outputs: the usages inside one view (`impact-analysis`, `search-field`,
    `search-object`), and each field's format in `export-db-schema --format yaml`.
- `download-metadata --no-counts` trims and also leaves out the record counts, which
  change whenever a record is added. It is for a file committed on a schedule. The reports
  then show every object as empty.
- `download-metadata --objects-only` trims further, to the data model alone: objects,
  fields and connections. It drops scenes, record counts, tasks, field rules and
  validation, and the default values in a field's format. It is for a tool that reads the
  schema. With no pages in the file, the commands that look for usage see only the data
  model and report most fields as unused. It refuses metadata whose objects or fields are
  not lists.
- `download-metadata` now prints which kind of file it wrote: raw export, trimmed or
  objects only. Each kind has its own default filename (`{APP_ID}_metadata.json`,
  `{APP_ID}_snapshot.json`, `{APP_ID}_model.json`), so a plain download cannot overwrite a
  trimmed file with the raw export.
- Library: `trim_metadata` and `dump_snapshot` do the same from Python, with
  `trim_metadata(data, counts=False)` and `trim_metadata(data, objects_only=True)`.
- Library: `KnackField` gains the properties `is_computed`, `is_read_only`,
  `is_connection`, `target_object`, `has_many`, `is_multi_choice` and `options`.
  `COMPUTED_FIELD_TYPES` lists the formula and equation types, and `READ_ONLY_FIELD_TYPES`
  adds `auto_increment`. They are not model fields, so `model_dump()` and `export-schema`
  are unchanged.
- Library: `collect_rules`, `RulesReport` and `diff_applications` are exported from
  `knack_sleuth`. The package now ships a `py.typed` marker.

### Fixed

- A metadata file is now read as UTF-8, whatever the system's default encoding. A file
  saved by another tool with the characters themselves, such as an accented field name,
  loaded with the wrong characters on Windows, or failed to load. The cache is read and
  written the same way.
- `app-summary` did not count `min` and `max` fields as formula fields. It now counts
  every type in `COMPUTED_FIELD_TYPES`, so `total_formula_fields` and
  `objects_with_formulas` rise for an app that has them.

## 0.13.0

### Changed

- Knack's own audit connections are no longer treated as relationships. Knack adds Created
  By, Updated By and Owned By to every object, each a connection to the Accounts object
  marked `isSystemField`. Counted as relationships, they joined every object to Accounts
  three times: on a real app with 63 objects that added 189 connections to the 127 real
  ones, made every object a hub, merged the app into a single cluster and put the
  modularity score at 1.0.
  - `list-objects`, `show-coupling`, `app-summary`, `export-db-schema` and
    `export-schema-subgraph` now leave these connections out, and say how many.
  - `--include-system-connections` on each of those commands counts them as before.
  - The JSON output of `list-objects` (`totals`), `show-coupling` and `app-summary`
    (`application.complexity_metrics`) gains `system_connections_excluded`.
  - The fields themselves are untouched: they are still listed as fields, and
    `find-orphans`, `search-field` and `impact-analysis` are unchanged.
  - Library: `KnackSleuth.generate_app_summary` takes `include_system_connections`
    (default `False`); `knack_sleuth.system_fields` has the helpers.
- Development dependencies filelock (4.3.3) and wcmatch (13.0) are upgraded past published
  advisories that failed the weekly dependency audit. Neither is installed with the package.

## 0.12.0

### Fixed

- `role-access-review` flagged dropdown menus as `UNRESTRICTED`. A menu is a list of links
  with nothing of its own to open, and each page in it sets its own access, so the flags
  buried the pages that matter: on a real app 7 of the 8 flags were menus. A menu with no
  views of its own now reads `OK`, is left out of the unrestricted count and of
  `role-access-summary`, and no longer counts as a login in front of a page that names it
  as parent. Such a page is flagged itself if it asks for a login and names no roles.
- Utility pages (Account Settings and other pages in the user menu) were described as
  needing a "Knack system-level account (beyond app profiles)", and one with no role limit
  was reported as `PUBLIC`. Knack's documentation says they are open to all logged-in users
  or to specific roles. They are now always login-required, and the note reads "In the
  logged-in user's menu, not the page menu".
- `role-access-review`'s warning "N scenes require login but have no profile restrictions"
  now counts the rows flagged `UNRESTRICTED`. It used the total of pages any login can
  open, which includes menus, utility pages and pages that inherit a role-less login.
- `role-access-review` listed the base Accounts object as a role with "Access to 0 scenes".
  Its key, `all_users`, stands for every logged-in user, so the line now gives the number
  of login-required scenes that have no role limit.
- `show-rules` printed some rule conditions as stored rather than as read. A condition on
  a roles field now names the role ("does not contain Admin (profile_113)" instead of
  `'profile_113'`). A date condition prints its date and time instead of the stored
  dictionary, and one that compares to nothing ("is blank", "is today") no longer prints
  the empty value Knack leaves on it.
- `app-summary --format markdown` left supporting entities and user profiles out of its
  Domain Model section, though both are in the JSON. On a real app 26 of 61 objects were
  never mentioned. Both buckets are now listed, so the five counts add up to the number of
  objects.
- `app-summary` reported `connection_density`, `avg_depth` and `modularity_score` as the
  integer `0` when there was nothing to divide by (an app with no objects or no scenes).
  They are ratios and are now `0.0`.

### Changed

These follow from the fixes above. Anything that reads the output may need updating.

- `role-access-summary`: `access_basis` no longer takes the value `utility`; a utility page
  is `role` or `any_login`. Dropdown menus no longer have a row.
- `role-access-review`: dropdown menus read `OK` instead of `UNRESTRICTED`, utility pages
  carry a new note, and `unrestricted_authenticated_scenes` no longer counts menus.
- `show-rules --format json`: a criterion on a roles field gains `value_names` (role key to
  role name). The stored `value` is unchanged.
- `app-summary`: `supporting_entities` is ordered by record count, largest first.
- Library: `KnackSleuth.generate_impact_analysis` returns the full report shape when the
  target cannot be classified (for example the key `nonsense`), with `error` set and every
  list empty. It used to return `{"error": ...}` alone. The CLI is unaffected: it prints the
  error and exits 1 either way.
- Development: the `show-rules`, `impact-analysis` and `app-summary` reports and the
  security hierarchy are declared as TypedDicts (`rules_report.py`, `impact_report.py`,
  `app_summary_report.py`), so the type checker sees a misspelt or missing key. They are
  still plain dicts at run time.

## 0.11.0

### Added

- `show-rules` lists page rules (`scenes[].rules`): the rules that hide a view, show a
  message or redirect away when a page loads. They are reported for every page that holds
  one of the object's views, and for pages whose rules test the object's fields. With
  `--view`, rules that only hide other views are left out. In the JSON output they are under
  `page_rules`.

### Fixed

- A page that shares its parent's slug and comes before the parent in the export resolved
  the slug to itself. `role-access-review` then showed a navigation path that listed the
  page as its own parent and left out its menu, and `--summary-only` left it out of the
  menu's `child_count`. A page is no longer a candidate for its own parent.
- `role-access-summary --role` could pick a role whose name differs by whitespace over one
  that differs only by case ("job admin" chose "Job  Admin" over "Job Admin"). The role
  name is now matched as written, then ignoring case, then ignoring stray whitespace, and a
  looser reading is used only when a stricter one finds nothing.
- `role-access-review` gave a page the concern `OK` when it adds its own login, with no role
  limit, below a public page. The summary counted it as unrestricted but its row did not
  say so. Such a page is now flagged `UNRESTRICTED`, like a top-level one. A page below a
  login-only page is still covered by the flag on that page.
- Table cells in `list-objects`, `find-orphans` and `cache list` printed a name ending in a
  backslash with two, and crashed on a key containing a closing tag such as `[/x]`. Cells
  now hold the text exactly as written.
- `role-access-review --summary-only` gave a menu a `child_count` of 0 for a page that still
  names a deleted menu, even though the page sits below one of the menu's member pages and
  its navigation path says so. A menu reference that points at no scene is now skipped when
  counting, as it already was when building the path.
- `show-rules` marked inline-edit rules as active wherever the view had `cell_editor` on,
  including on a details view or a link column that cannot be edited in place. Rules are
  now active only on a field column of a table; anything else is listed as inactive with
  the reason.
- `show-rules --object` collapsed a page rule into "N rule(s) hiding other views" when the
  page was listed only because its rules test the object's fields. Those rules are the
  reason the page is shown, so they are now printed in full. Each page in the JSON
  `page_rules` says how it was matched (`matched_by`: `views` or `criteria`).
- A scene whose `menu` value is not a scene key (a list or an object) crashed
  `role-access-review`, `role-access-summary` and, since it began using the same analysis,
  `app-summary`, with a `TypeError`. Such a value now reads as "no menu".
- Looking up an object by name could pick the wrong one when two names differ only by
  whitespace ("Job  Status" and "Job Status"): the first in the export won. The name as
  written now wins, and a name that matches two objects only after whitespace is ignored is
  reported as not found instead of guessed.
- `role-access-review` reported a login page as PUBLIC when its login view's role limit was
  off and the page did not set `authenticated` itself, and reported the pages below it as
  public too. A page with a login view now counts as requiring a login whatever its role
  limit says; with the limit off it gets the `UNRESTRICTED` concern. On a real app this
  moves 2 pages from public to login-required.
- `list-objects` reported twice the number of connections in its total line and in
  `totals.connections` of the JSON output (228 for an app with 114), because it added each
  object's inbound and outbound counts. Each connection is now counted once, by its field
  key, so one that only a single object records is still counted. The per-object `Total`
  column is unchanged.
- `role-access-summary --role` did not find a role whose name was saved with a stray space.
  Role names are now matched like object and field names, ignoring case and extra
  whitespace.
- `show-rules` named no field for a condition on the logged-in user (`profile_3-field_9`,
  `all_users-field_9`) or on a connected record (`field_4-field_9`). These now read
  "logged-in user's Email" and "Program > Title".
- Names containing square brackets were read as Rich markup in terminal output: a field
  called "Amount [usd]" printed as "Amount", and a name containing a closing tag such as
  `[/internal]` crashed the command with a `MarkupError`. Every command now prints names,
  keys, paths and identifiers exactly as written. JSON, CSV and Markdown output was never
  affected.
- An object or field whose name was saved with a stray space ("Status ") could not be found
  by the name you can see: `search-field Status` answered "Did you mean: Status ?". Name
  lookups now ignore leading, trailing and repeated whitespace.
- `show-rules` ignored the record rules that run when a table cell is edited in place
  (`columns[].edit_rules`), and listed such a table under "no form rules or action links".
  They are now reported as an `inline_edit` trigger, including when they change another
  object through a connection. Rules left behind on a table or column whose inline editing
  is off are listed as inactive. On a real app this adds 7 rules on 6 columns, 5 of them
  active.
- `role-access-review --summary-only` inflated `child_count` for a page whose name is part
  of another page's name: "Jobs" was credited with everything under "Jobs Archive". Children
  are now counted by following parent pages, not by matching names. On a real app two rows
  dropped from 9 to 6 and from 10 to 1.
- `app-summary` miscounted three access and navigation figures. They now agree with
  `role-access-review`:
  - Public and authenticated scenes were counted from each page's own `authenticated` flag,
    so a page behind a login page counted as public. On the sample app it reported 63 of 65
    pages as public; none are.
  - Navigation depth compared a page's `parent` (a slug) with scene keys, so it never went
    past 2. Parents are now followed by slug, a page below a namesake counts as a level,
    and a loop of parents never counts a page as its own ancestor.
  - "Role-restricted scenes" counted pages that have a layout. It now counts pages limited
    to named roles, directly or through an ancestor.
- `show-rules` dropped the span from relative date conditions: "is during the next 7 days"
  printed as "is during the next". The span is now shown, and is in the JSON output as
  `range` on the criterion.
- `show-rules` printed the recipient of a form's email notification as `None: None ?`. These
  recipients are bare addresses with no type or mode; they now show as a masked `to:`
  address, and the rule is labelled `Email notification`.
- `role-access-review` and `role-access-summary` read a leftover `allowed_profiles` list as
  a role restriction when `limit_profile_access` was off. Knack keeps the list after the
  "limit to roles" switch is turned off and no longer enforces it, so such a page was
  reported as locked to those roles when any logged-in user could open it. A login view's
  list now counts only while its `limit_profile_access` is on, and a page's own list is
  ignored when its `limit_profile_access` is `false`; these pages get the `UNRESTRICTED`
  concern instead (#24).

### Changed

These follow from the fixes above. Anything that reads the output may need updating.

- `app-summary`: `ui_architecture.scene_patterns`, `ui_architecture.navigation_depth` and
  `access_patterns.role_usage.scenes_with_role_restrictions` hold different, corrected
  values. Keys are unchanged.
- `list-objects`: `totals.connections` is half what it was.
- `role-access-review`: pages behind a login view with no role limit, and the pages below
  them, are now login-required instead of public; a page whose leftover role list is no
  longer enforced loses its roles and gains `UNRESTRICTED`.
- `show-rules --format json`: adds `page_rules`, triggers of kind `inline_edit`, `range` on
  relative date criteria, and `field_name` on criteria that test the logged-in user or a
  connected record. Notification recipients are `type: custom` with a masked address
  instead of `type: null`.
- Development: no complexity suppressions remain; the lint baseline is down to 2.

## 0.10.0

### Fixed

- `find-orphans` reported fields as unused when only other metadata named them: a
  connected-field formula (`{field_2.field_1}`), an equation stored as a list, a sum/count
  field or its filters, a conditional rule, validation, a scheduled task, or a page rule.
  These now count as usages (`field_reference`, `object_reference`, `scene_reference`), so
  `search-field`, `search-object`, `impact-analysis` and `app-summary` report them too. On a
  real app, 12 of 203 reported orphans were in use.
- `impact-analysis` of a field ignored the formula, rule, task and page-rule references that
  `find-orphans` now counts, so a field used only in a page rule scored `none`. Sum, count
  and similar fields that name it are now under `formulas` (with `equation: null`); object
  rules, validations, tasks and page rules are under a new `direct_impacts.rules`. Both count
  toward the score, and object analysis picks them up from the object's fields too.
- `impact-analysis` scored views and forms that no page shows. They are still listed, with
  `orphaned_view: true`, but no longer count, and their scenes are not listed as affected.
- `impact-analysis` of a field left out the pages of the forms that use it; object analysis
  already listed them.
- `app-summary` listed some objects twice in `transactional_entities` or `supporting_entities`,
  and listed core entities there as well, so the markdown counts were inflated (41
  transactional entries for 25 objects on a real app). Each object is now in exactly one
  category.
- DBML exports failed to load in dbdiagram and other DBML tools: every `Ref` pointed at the
  target's identifier field, which `structural` and `minimal` detail leave out, or at a column
  that doesn't exist when the target has no identifier, and quotes in the app name broke the
  project `Note`. Each table now declares the Knack record `id` as its primary key, Refs point
  at it, outbound connection columns appear at every detail level, and strings are escaped.
  The identifier field is no longer marked `pk`; its comment says `identifier` instead.
  Checked with `@dbml/core`: master's export of a real app gave 228 errors, now none.
- Mermaid exports drew one relationship per pair of objects, so a second connection between
  the same two objects disappeared (95 of 114 connections shown on a real app). Every
  connection now has its own line. Double quotes in a field description or connection name no
  longer break the diagram.
- DBML, Mermaid and YAML exports, and `app-summary`'s relationship `type`, read one-to-many
  connections backwards. Knack's `has` is how many connected records each connecting record
  holds, and `belongs_to` how many connecting records each connected record can belong to,
  so `Events.Client` with `has: one, belongs_to: many` is many Events to one Client. Real
  records confirm it: no Event holds two Clients, and one Client is on up to four Events.
  These were drawn as one Event to many Clients (`||--o{`, `<`, `one-to-many`,
  `one_to_many`); now they are `}o--||`, `>`, `many-to-one` and `many_to_one`, and the
  reverse for `has: many, belongs_to: one`. One-to-one and many-to-many are unchanged.
  In YAML, an inbound connection's `relationship_type` reads from the object listing it,
  so Clients lists the Events connection as `one-to-many`.
  `show-coupling` and `search-object` printed Knack's raw pair (`[one → many]`,
  `"one to many"`), which reads the same wrong way. They now print the same labels:
  `show-coupling` from the object shown (its JSON gains `relationship_type`), and
  `search-object`'s `relationship` from the connecting object.
- One null in the metadata, such as a view with `name: null`, made every command exit with
  a multi-line pydantic dump. A null now means "absent": fields with a default take it, and a
  null name, slug or inflection falls back to the key. Of 879 places in the sample metadata,
  a null used to break loading in 109 and now breaks it in 42. Those 42 are keys, types,
  connection targets and null list entries, and they now fail with one line naming the
  path, for example `Invalid metadata at application.scenes[2].views[0].key: Input should
  be a valid string, got null`.
- A null entry in a view's `allowed_profiles` crashed the security report.
- `impact-analysis` and `app-summary` list scenes and clusters in the same order on every run;
  they used to depend on Python's per-process string hashing.

### Changed

- `impact-analysis` fills `cascade_impacts.affected_objects` with the other objects that
  connect to, compute from, or have rules on the target. It was always empty. The
  always-empty `cascade_impacts.dependency_chains` and always-null
  `metadata.analysis_timestamp` are removed, and an unknown target type is an error instead
  of an analysis with likelihood `unknown`.
- `download-metadata` now goes through the same cache-then-API loader as every other
  command, so a download also refreshes the local cache, and an unreadable cache file reports
  the same warning everywhere.
- `impact-analysis` and `app-summary` reject an unknown `--format` before loading metadata.
- Development: `cli.py` (3,400 lines, 27 lint suppressions) is now the `knack_sleuth.cli`
  package, one module per command group, with no suppressions. `knack-sleuth` and
  `from knack_sleuth.cli import cli` work as before; `python -m knack_sleuth.cli` also works.
- Development: a lint ratchet (`scripts/lint_ratchet.py`, run in CI and pre-commit) fails
  when `# noqa`-suppressed findings or config-level ignores increase. Decreases pass;
  `bump-my-version` lowers `lint-baseline.json` in the release commit, and CI on a release
  tag fails if the baseline is looser than the code. Coverage floor raised from 72% to 90%.

## 0.9.2

### Fixed

- `app-summary` classed an object with exactly 100 records as neither a small lookup table nor
  a large transactional table, so it fell through to "supporting". 100 now counts as
  transactional.

## 0.9.1

### Fixed

- `export-schema --mode <unknown>` no longer prints a second, misleading "Failed to generate
  or save schema: 1" error after the real one. This was found by ruff's TRY301 rule.
- `export-db-schema --format mermaid` no longer emits attribute names that Mermaid can't parse
  when a field name contains ª, ¹, ², ³, µ, º, ¼, ½ or ¾ (e.g. "Area m²"). Field names are
  Unicode-normalised first, so "Area m²" becomes `areaM2`. This was found by a hypothesis
  property test.

### Changed

- `rich` is now a declared dependency. It was already installed through typer, but the CLI
  imports it directly.
- Development: CI also checks formatting (`ruff format`), dead code (vulture), declared
  dependencies (deptry), a minimum coverage (lines and branches combined) and the built wheel.
  The 3.11–3.13 test jobs now actually run on those versions; previously `.python-version`
  made every job run on 3.14. Dependency vulnerabilities are audited by a separate workflow
  that doesn't gate releases. A pre-commit config, an expanded ruff rule set and hypothesis
  property tests were added.

## 0.9.0

### Added

- `show-rules --object <name|key> [--view view_NNN] [--format json]` shows what an object's
  forms, action links and scheduled tasks do:
  - Email rules: subject, recipients and conditions. Record-field recipients appear by field key
    and name. Custom addresses are masked to their domain. Bodies and sender addresses are never
    printed.
  - Record rules: field = value assignments, plus connected-record updates and inserts.
  - Submit rules: message, redirect or child page.
  - Scheduled tasks, with their run status.
  - Record rules on other objects' views that change this object through a connection, with
    the conditions and emails of the same click or submit.
  - Conditional field rules, which set values whenever a record is saved.
  - Views on the object that have no rules, so "nothing here" can be seen rather than inferred.
  - Rules on orphaned views are flagged unreachable.
  - A warning when an email rule uses a field that a record rule on the same trigger blanks
    first. Email rules run after record rules.
- Object lookup falls back to an object's singular or plural inflection when only one object
  matches, so `--object Applicant` finds an object named "Applicants".

### Fixed

- `app-summary` no longer crashes when a connected object has no connections of its own.
  This was found by pyrefly.

### Changed

- Crash tracebacks no longer print local variables. Commands hold raw app metadata, which can
  include email bodies and addresses.
- CI now gates on `ruff check` and `pyrefly check` as well as the tests, and `uv sync --locked`
  fails on a stale lock file. The publish workflow runs the same checks first and publishes only
  if they pass. Ruff now lints `tests/` too.
- The `knack-explorer` skill now fires on behaviour questions as well as schema questions, such as
  "does this button send an email?", "what happens when a user submits X?" and "which roles can
  change this?". It also states that a code search finding nothing does not prove nothing happens.
  It gains a "Behaviour lives in view rules" section, a worked example, and guidance on checking
  the age of a cached snapshot and fetching fresh metadata without credentials. Run
  `knack-sleuth install-skill --force` to update an installed copy.

Earlier releases are recorded in the git history.
