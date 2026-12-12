# Proxy Studies (Parent–Child) — Plan Notes

Status: draft, decisions recorded through 2026-11-30. Not yet an implementation plan.
Implemented from this record: encryption 26–28 (roster plain text, sealed deadline, owner-bound
tokens, migration `0029`), 2026-11-30. The identity split 29–37 is implemented from the
2026-11-30 design review: `participant_id` (app key / alias), `supplied_participant_id`
(the id from study setup) and `participant_id_policy` (`alias` by default,
`as_supplied` on request), migration `0030`.
Source: [dfsp-spirit/trac#142](https://github.com/dfsp-spirit/trac/issues/142) — issue body plus the comments of 2026-11-25 (meeting decisions, technical plan), 2026-11-26 and 2026-11-27; [#165](https://github.com/dfsp-spirit/trac/issues/165) and [#168](https://github.com/dfsp-spirit/trac/issues/168) with their 2026-11-30 updates (encryption, participant identity).
This file records the decisions taken so far and the clarifications from the 2026-11-26 and 2026-11-27 reviews, so the issue can be rewritten in one pass later.

Related existing docs: [Testing & environment](../../docs/agents/testing.md), [Backend agents](../../docs/agents/backend.md), [Database agents](../../docs/agents/database.md), [External tasks v2 spec](external-tasks-v2.md) (house style for this kind of document).

Implementation plan: [proxy_studies_implementation.md](./proxy_studies_implementation.md) — phases, files, test data.

---

## 0. Intended workflow (clarified 2026-11-27)

This is the behaviour everything else has to serve. Read it before the data model.

A proxy study is a **closed study with a fixed roster**. The KI's file (parent id, child ids, names, deadline) must be uploaded *before the study starts*, so a parent's link can never fall back to the stand-in participant an open study creates.

**Each child gets their own 7-day questionnaire.** A child is *not* a second dimension of a day ("Monday for child 1" vs. "Monday for child 2"); the parent fills one complete questionnaire per child, one after the other. The parent's walk through the study is linear:

1. The parent opens their own invitation link, `?study=...&pid=<parent_id>`. The link names no child, and the client never has to know which children exist.
2. The server resolves the family and presents the **first child whose questionnaire is not finished**. For a fresh family that is the first child in file order.
3. The parent fills that child's diary. The day view shows that child's name, so "which child am I in" is a property of the page, not of the day.
4. On submit, the server looks for the next unfinished child. If there is one, the client shows **that child's questionnaire instead of the thank-you page**; only when no child is left does the family reach the thank-you page, once.
5. A reload, a new tab or a second visit lands on the same child, because the **active child is derived from completion state, never stored**. So there is no "which child" parameter, no subject switch and no server-side selection state — which is exactly the requirement in §8.2.
6. Optional convenience: when the parent starts child 2, 3, … and a previous child's diary exists, the app offers to **copy that diary as a template**. The parent accepts or rejects; rejecting starts from a blank diary. The copy is a convenience for the parent, and it is research-relevant: a copied diary is not independent data (see §9.12).

Consequences worth keeping in mind while reading the rest of this document:

- The parent is a **credential, not a respondent**: the parent row carries the link and the family, never a diary of its own (decision 3 in §2).
- "Unfinished child" (step 2 and 4) is the definition the whole flow hangs on; it must have exactly one meaning, shared by the server, the stage machine and the admin views (§9.5).
- Because children are sequenced, the two questionnaires must not overlap in time, so one family deadline is enough (§9.7) and the children can share the study's day labels and catalogue unchanged.
- Copying a whole questionnaire is a *participant-level* action; the existing copy feature ([copyDay.js](../../frontend/src/js/ui/copyDay.js), `POST .../day-copies` in [api_diary.py](../../backend/src/trac_timeuse/api_diary.py)) copies days *within* one participant and cannot be reused as-is.

---

## 1. Problem

A parent fills out the diary for two children, so the app must know *who a given diary belongs to*, and the parent must be able to work on two separate questionnaires without the client being able to choose identities.

**Why it cannot be done client-side** (the actual justification for the feature): today the participant id *is* the credential. It is carried in the invitation link and used directly as the request identity (see [participant_ids.py](../../backend/src/trac_timeuse/participant_ids.py) and [participant_context.py](../../backend/src/trac_timeuse/api_deps/participant_context.py)). A client that may send a child's id can read and write that child's diary. The parent→child relation therefore has to be **server-side state**; the subject of a write is resolved on the server, never taken from the request.

## 2. Decisions taken (meeting 2026-11-25, refined 2026-11-26)

1. KI supplies a CSV/TSV roster per study, uploaded through the admin interface.
2. A server secret decrypts the name/deadline columns (Fernet, AES-GCM or similar).
3. In proxy studies the parent cannot fill out a diary for themselves — only for the children.
4. A parent fills out **two separate 7-day questionnaires**, one per child.
5. Direct use of a child link is not possible.
6. Data export yields one row per child; no rows for parent users.
7. The participants/users endpoint gains a column telling `parent` from `child`.
8. API activity export and scientific CSV export: one row per child, child id but **no name**.
9. Scientific CSV export may gain `response_type` (`proxy_response` / `self_response`).
10. A study is either self-report or proxy-report — never mixed.
11. Proxy studies can never be open (no invitation-less joining, no public listing).
12. Proxy studies ship later than the first self-report studies (2–3 months), but schema changes should land before 1.0 to avoid post-production migrations.

### 2a. Decisions taken 2026-11-27

13. **Children are sequenced, not concurrent** (§0): one questionnaire per child, the next one starts after the previous one is submitted or skipped, and the active child is derived from completion state.
14. **Consent and instructions happen once per family.** The child's stage reads the family's consent/instructions, not its own row.
15. **The parent row is never stamped as submitted**; the parent's completion is derived from the children (`derive_only`). Each child's own `study_submitted_at` is what advances the sequence.
16. **The deadline is a hard stop**: no write is accepted after it, not even on a questionnaire in progress, and that includes **submit and skip**. A family that filled everything but did not submit in time is reported as not submitted; the data that exists stays in `activities` and is not reinterpreted (`submitted = false`).
17. **Finishing definition:** a child is *finished* when its row has `study_submitted_at` — set by submitting **or** by skipping. A skip in a proxy study applies to **every still-unfinished child at once** (the parent abandons the study, not one twin); children already submitted stay submitted, so "fill child 1, then skip" yields child 1 `submitted` and child 2 `skipped`, and the researcher excludes it in analysis.
18. **The template copy is unmarked**: one server-side action, no provenance column. Accepted consequence, to be documented for the researchers: a questionnaire seeded from a sibling is not independent data, and nothing in the export says so.
19. **Child names are encrypted at rest**, per the KI's requirement. They are not searched, not re-exported and not shown in the participants endpoint; the pid remains the only identity our app needs (since 2026-11-30 that pid is the app key — under `alias` policy the random alias, not the institute's id: decision 29). `display_name` ("For: Tim") is the child's first name and exists only so a parent does not mix up the twins.
20. **One shared key**: the KI operates the server and holds the key, so file decryption and at-rest encryption use the same secret. First key encrypts, all keys decrypt (§7.3).
21. **The runtime-config backup carries ciphertext**, so a restore needs the same key set. The key itself is never in the backup.
22. **The admin UI shows pids only** for proxy participants — no decrypted names, so the name column is hidden and search runs on ids. (2026-11-30: "pids" means both identities where there are two — the alias the app uses and the institute's id a human recognises, §7a; looking up by the institute's id is a POST, decision 34.)
23. **One end text for the family**: thank them for taking part, with no commentary on which child was filled, skipped or missed. Proxy studies therefore do not use `study_text_end_skipped`.
24. **An encryption health check in the admin interface is required**, not optional: the KI operates the server and must be able to verify the key after a change, a restore or a redeploy, before any parent notices (§7.6).
25. **No silent degradation when the key fails.** Showing a child's pid instead of the name does not help a parent tell twins apart, so the app must surface the problem rather than quietly serve a page without the name.

### 2b. Decisions taken 2026-11-30

Encryption and participant identity, from the meeting updates in
[#165](https://github.com/dfsp-spirit/trac/issues/165) and
[#168](https://github.com/dfsp-spirit/trac/issues/168).

26. **The roster arrives in plain text and we encrypt.** The KI does not encrypt
    the file. Its columns are `parent_id, subject_id, subject_name,
    latest_possible_submission_at` (§6); the name is validated with
    `display_names.validate_display_name` and *then* sealed for storage. The
    "foreign envelope" seam (`decode_incoming`) and the `tud roster encrypt` CLI
    helper are dropped: there is no foreign envelope any more. This also closes
    §9.13 — the crypto-format email is no longer on the critical path.
27. **The deadline is encrypted at rest.** `study_participants` carries
    `proxy_deadline_at_encrypted` on the parent row instead of a plain
    timestamp (§7.1). Correction to the earlier reasoning: the deadline is
    **never compared in SQL** — it is read in `diary_access.family_deadline`
    and serialised in one admin payload — so the cost is one decrypt per request
    that needs it, not a query rewrite.
28. **Ciphertext is bound to its owner (AAD).** `encrypt_text(value, *, aad=None)`.
    The AAD is the row's `participant_id`, i.e. the app key. A token copied from
    one participant row to another then fails to decrypt instead of silently
    showing another child's name. The AAD itself is never stored in the token.
29. **Every participant has two identities.** `participant_id` stays the app key
    — the URL token, the DB key, what logs and error messages carry. The new
    `supplied_participant_id` holds the id from study setup when one was
    supplied: unique per study, nullable, because participants we generate for
    open studies have none.
30. **A per-study `participant_id_policy`, values `alias` (default) and
    `as_supplied`.** Not a boolean: a boolean named like `use_alias_ids: false`
    reads as "no ids", and a third mode is conceivable. `alias` generates a
    random 25-character alias for **every** supplied id — self-report subject,
    proxy parent and proxy child — and stores the supplied id as
    `supplied_participant_id`. `as_supplied` writes the supplied id into both
    columns and generates nothing, which is what an integration needs when it
    *reconstructs* URLs from its own ids (the external-task round trip in the
    internal pilot: the recruiting system tells both servers the same id and
    builds the return URL itself).
31. **No deployment-wide default.** New studies get `alias`; a study that needs
    `as_supplied` sets it explicitly in its configuration. A deployment-wide
    environment variable was considered and dropped: the policy is visible per
    study, and an env default would make the effective value depend on a
    variable an admin cannot see in the config file.
32. **The policy is immutable once a participant exists**, unless an explicit
    admin action is designed later. Flipping it invalidates every mailed link
    and, under `alias`, orphans AAD-bound ciphertext (28).
33. **Open studies always use an alias**, and a non-`alias` policy is rejected
    at config-import time rather than ignored. An open study has no supplied
    ids: the client-generated `pid` (or one a visitor arrives with) *is* the app
    key, and the policy must not replace it.
34. **A URL never carries the supplied id.** The invitation-link download
    carries three columns — `supplied_participant_id`, `participant_id` and the
    link, which contains only the alias (§7a). Looking a participant up by
    supplied id in the admin interface is a **POST** form that resolves the id
    server-side and redirects to the alias-filtered page, so the id does not
    land in a URL, the browser history or an access log.
35. **One link per proxy family, for the parent.** Children never get a link
    (confirms decision 5). Their aliases exist so that anything child-related
    that ever needs a token has one ready, without exposing an id.
36. **The export column set is fixed; the values may coincide.**
    `participant_id` is always the app key (the alias under `alias` policy) and
    `supplied_participant_id` is the supplied id. Under `as_supplied` the two
    are equal. A CSV whose columns depend on a study setting would break every
    analysis script, and the pinned export-column test exists to prevent that.
37. **The participant-id rule constrains URL tokens only.** Under `alias` the
    supplied id is stored as `supplied_participant_id` and validated loosely
    (trimmed,
    non-empty, ≤ 255 characters, no control characters, unique per study), so
    ids with characters that would be unsafe in a URL are accepted. Under
    `as_supplied` the supplied id *is* the URL token and
    [participant_ids.py](../../backend/src/trac_timeuse/participant_ids.py)
    applies in full.

### 2c. Decisions taken 2026-12-12

From [dfsp-spirit/trac#191](https://github.com/dfsp-spirit/trac/issues/191)
(follow-up from manual testing of the proxy demo; the "second child cannot be
edited after copying" report was #192, fixed separately).

38. **The welcome page names how many children there are, and lists them in
    roster order by name.** This
    narrows §0's "the client never has to know which children exist" to "the
    client never has to know their ids": `study-config` gains
    `proxy.children`, a name-only list (`{index, display_name}`) built from the
    family, so a parent can see which diaries are coming. No child id enters
    that list, and consent/instructions remain family-level.
39. **A copied questionnaire is presented as a starting point to adapt, not as
    a shortcut.** The between-children default text and copy button say so. Right
    after a copy the client knows the week is complete but untouched, so the
    diary shows an adaptation notice instead of the "ready to submit" banner and
    call to action, and the review requires an explicit acknowledgement ("I have
    gone through the entries ...") before the submit button unlocks. This is
    client-side only and remembers nothing: decision 18 (no provenance) stands,
    and a reload simply shows the normal ready state again. The state clears on
    the first edit, because the parent has then started adapting.
40. **The review title names the child in proxy studies** ("Check the diary for
    Tim"), from `participant_display_name`; a self-report study keeps the
    generic title even when it stores a name.

## 3. Data model (current design)

### 3.1 Study

- `studies.allows_proxy BOOLEAN NOT NULL DEFAULT FALSE` — the data-source axis. Self-report is the default. (Naming note: the repo convention is `allow_*` / `require_*`, e.g. `allow_unlisted_participants`, `allow_skip_timeuse`; the final column name is fixed in the implementation plan, because it cannot change after 1.0.)

### 3.2 Participants

There is no global `users` table and there will not be one: identity is study-scoped. The target is `study_participants` (unique on `(study_id, participant_id)`, see [models.py](../../backend/src/trac_timeuse/models.py)).

New data per participant:
- the child's name — encrypted at rest (decision 19), never searched, exported or listed; the roster column is plain text since 2026-11-30 (26),
- the latest possible submission time — one value per family, therefore on the parent row, encrypted at rest since 2026-11-30 (27, §7.1). Decision 16 makes it a hard stop; the earlier note that this needs it in plaintext was wrong, the value is never compared in SQL,
- the two identities (29, §7a): `participant_id` is the app key and the URL token; `supplied_participant_id` is the id from study setup when one was supplied,
- on the child row: the parent link (§3.3). No order column: "first unfinished child" (§0) sorts by insertion order (`study_participants.id`), which is file order on a fresh import and stays stable across reloads and re-uploads.

### 3.3 Parent → child relation: **1:n** (confirmed by KI, 2026-11-27)

One respondent, N subjects. For the twin study: one parent row, N child rows. N is not fixed at two — the roster is long-format (§6), so the model must not have `twin1`/`twin2` slots.

Design: a nullable self-reference on the child row. To keep links inside one study, the column stores the **participant id** and the FK is composite over the existing unique constraint:

```
proxy_participant_id  ->  FOREIGN KEY (study_id, proxy_participant_id)
                          REFERENCES study_participants (study_id, participant_id)
```

(A reference to `study_participants.id` would need an extra `UNIQUE (study_id, id)`, which the existing `uq_study_participant` does not provide.) 1:n was chosen because it makes "is this a parent or a child" a single column check and structurally prevents the state where a participant is both proxy and subject.

DB-level constraints to add: no row may point at itself, and each parent must belong to the same study as its children (the composite FK does that).

**Status: 1:n confirmed.** If the KI ever sends both parents for one child, the model becomes n:m (`proxy_links(proxy_participant_id, subject_participant_id)`), which is a migration, not a rewrite — the composite-FK pattern carries over.

## 4. Dropped from the earlier technical plan

| Idea in the issue | Decision |
| --- | --- |
| `users.can_self_report` | **Dropped.** It is fully derivable: self-report study ⇒ everyone may self-report; proxy study ⇒ nobody may (parents act for children, children do not fill out at all). A stored copy can only drift from `studies.allows_proxy`. |
| `responses.respondent_type` | **Dropped.** There is no `responses` table; a "response" is the set of `activities` rows plus `study_participants.study_submitted_at`. The value is constant per study, so it is derived in exports instead of stored per activity row. |
| `ENUM` column type | **Dropped.** Repo convention is `String(n)` + `CHECK` (e.g. `skip_reason_code`, `audience`) to stay DBMS-neutral. |
| Generic per-user "custom fields" store, per-day descriptions | **Deferred** — see §10. The decided feature is narrower: names + deadline + parent/child links. |

## 5. Role derivation (replaces `can_self_report`)

Role is computed, never stored:

- self-report study ⇒ every participant is `self`;
- proxy study ⇒ look at the proxy link: listed as respondent ⇒ `proxy`, listed as subject ⇒ `subject`.

In a consistent roster every participant of a proxy study is in exactly one of the two positions, so the derivation has no "unknown" case. A participant in neither position is an **import error**, not a runtime null (that is the state a half-applied upload produces).

The participants endpoint (`/api/admin/participants`) shows this role; a parent is complete when **every child is finished** in the sense of decision 17 (submitted or skipped), derived rather than stored (decision 15).

## 6. Roster import

Reuse the existing roster upload, `POST /api/admin/studies/{study_name_short}/import-participants` in [api.py](../../backend/src/trac_timeuse/api.py) — it already parses CSV/TSV via [tabular_files.py](../../backend/src/trac_timeuse/tabular_files.py), validates ids through [participant_ids.py](../../backend/src/trac_timeuse/participant_ids.py), upserts `display_name`, fails the whole file on any bad row, and supports `dry_run`.

New columns — **long format, one row per child** (confirmed by KI, 2026-11-27;
**revised 2026-11-30: the file is plain text and we encrypt**, decision 26):

| Column | Type | Notes |
| --- | --- | --- |
| `parent_id` | string | Must also be a valid participant id. Repeated on every row of the same family. |
| `subject_id` | string | The child's participant id. Exactly one per row; N rows per parent. |
| `subject_name` | string | The child's first name, **in plain text in the file**. Validated with `display_names.validate_display_name` and then sealed for storage, so there is one name rule and no plaintext name reaches the database. |
| `latest_possible_submission_at` | string | An ISO 8601 instant with explicit UTC offset, **in plain text in the file**, then sealed for storage (§7.1). A bare `YYYY-MM-DD` date is also accepted and read as the last second of that day in UTC (**added 2026-12-09**). Repeated per family row — all rows of one parent must carry the **same** value, and it is stored **once**, on the parent row. |

Consequences of the long format: the unit of a row is a child, not a family, so the import groups rows by `parent_id`; the parent row is created once per group; the row order of the file becomes the questionnaire order through insertion order (§3.2), with no extra column; and the deadline is a family-level value that the file repeats.

**Twins short format (added 2026-12-09).** The institute we work with recruits twins only and exports one row per family: `parent_uid, twin1_uid, twin1_firstname, twin2_uid, twin2_firstname, latest_possible_submission_date`. It is parsed by `proxy_roster.parse_twins_roster` into the same families and written by the same `apply_proxy_roster`, so ids, sealing and the unlink rule do not fork. Both twin ids are required; a family with one child or with more than two stays in the long format. The deadline accepts the same spellings as above, and a parent may appear in only one row.

Validation rules (all whole-file errors, like the existing roster):

- ids are the supplied ids: under `alias` policy they are validated loosely and stored as `supplied_participant_id` (decision 37), under `as_supplied` the shared participant-id rule applies in full;
- a child id must appear exactly once in the file, and no id may be both a parent and a child (in any row), nor its own parent;
- every row of one `parent_id` must carry the **same** deadline; a differing value is an error rather than a last-wins;
- the deadline must parse as ISO 8601 **with offset** (`Z` or `±HH:MM`); a value without an offset is read as UTC (app-wide convention, same rule as `data_collection_start/end` in [studies_config.py](../../backend/src/trac_timeuse/parsers/studies_config.py)); a bare `YYYY-MM-DD` date is accepted since 2026-12-09 and read as `23:59:59` UTC of that day;
- deadline must be **≤ the study's `data_collection_end`** and (recommended) **≥ `data_collection_start`**;
- a deadline already in the past is a warning, not a silent success.

Idempotency: re-uploading matches rows on `supplied_participant_id`, so an existing participant keeps their alias (§7a.4), and updates names/deadline (like the current `display_name` upsert). Open: what a re-upload that *removes* a child does — unlink only, or also delete that child's activity rows (§9.6).

## 7. Encryption

Decided 2026-11-27 (decisions 19–22, 24–25), **revised 2026-11-30** (26–28): the
file arrives in plain text, we encrypt with our own envelope, and the ciphertext
is bound to its owner. The key is still the KI's — they operate the server and
are the data controller — but the format is now entirely ours, so the
"foreign producer" constraint behind §7.3 and §9.13 no longer applies.

### 7.1 What is encrypted

- **The child's name, at rest.** Column `study_participants.subject_name_encrypted`, `String(512)`. A typical name yields 105 (AES-GCM) to 165 (Fernet) characters, but the bound has to cover the worst case: the name rule allows 50 *code points*, and 50 four-byte UTF-8 characters are 200 bytes, which seals to ~304 base64 characters. `String(255)` would fail on a valid name; `display_name`'s `String(64)` cannot hold a token at all. `display_name` stays the plaintext slot for self-report studies.
- **The child's name, on the way in** — plain text in the roster file since 2026-11-30 (26), validated with `display_names.validate_display_name` and sealed before it is stored. So there is exactly one name rule, and the roster cannot introduce a name the app would reject.
- **The deadline, at rest** — `proxy_deadline_at_encrypted` on the parent row (27). The earlier justification for keeping it plain ("a comparison on every write") does not hold in the code: the value is never compared in SQL, only read in `diary_access.family_deadline` and serialised in one admin payload, so the cost is one decrypt per request that needs it.
- **Bound to its owner** — every token carries the row's `participant_id` as associated data (28), so moving ciphertext between participants fails to decrypt rather than silently showing another child's name.
- **Nothing else.** Encrypted values are never searched, sorted, joined, exported or listed.

### 7.2 How a column says it is encrypted

Convention over framework: **a column whose name ends in `_encrypted` holds a ciphertext token in the envelope of §7.3, and no other column does.** One small module owns the rule ([`encrypted_fields.py`](../../backend/src/trac_timeuse/encrypted_fields.py)):

```
ENCRYPTED_SUFFIX = "_encrypted"
encrypt_text(value, *, aad=None) / decrypt_text(token, *, aad=None)
is_encrypted_field(name) / mask(value) / probe(...)
```

The module is the only place that knows the format, so settling the KI's format later is a change to one file, not to the model or the import.

Not a generic custom-field store (there is one encrypted value; a generic store would make "no name reaches an export" untestable), and **not** a transparent SQLAlchemy `TypeDecorator`: `StudyParticipant` rows are bulk-loaded by every export and admin list, so a model-level decorator would let a missing or wrong key break self-report studies too. Field encryption must not be able to take down code that does not use it.

One resolver keeps the two storage slots from drifting:

```
participant_display_name(participant) -> decrypt(subject_name_encrypted) or display_name
```

Called by the study-config payload, the admin views and the runtime-config backup. Nothing else reads the encrypted column.

### 7.3 Key

- One shared secret, `TUD_FIELD_ENCRYPTION_KEYS`, comma-separated: **the first key encrypts, all keys decrypt**. The KI's key is the only entry, which also means the KI can decrypt their own data (§7.5).
- Configured like the other server secrets ([.env.example](../../backend/.env.example), [settings.py](../../backend/src/trac_timeuse/settings.py)). Never in the DB, in study config, in logs or in the audit log; an import failure must not echo a decrypted value or a token.
- **Startup validates the format only** (key present, right length, decodable) — the app must stay API-only at startup and not touch the DB. A missing or malformed key is a clear startup error, not a 500 later.
- **Rotation needs no extra machinery if the envelope carries no key id**: decrypting tries each configured key in turn (with one or two keys the cost is nil). If the KI's format turns out to be raw AES-GCM without any key identifier, that trial decryption is the mechanism; Fernet brings it for free. A prepended version byte is worth asking for either way.
- **The envelope is specified byte-for-byte** in `encrypted_fields.py`, and since 2026-11-30 it has a single producer (us), so the specification is a code contract rather than a negotiation: `v1.` + base64url of `nonce (12 bytes, random per value) || ciphertext || tag`, with the owner's `participant_id` as associated data and no key identifier (rotation tries each configured key).
- A decryption failure maps to a fixed message and logs the participant id only — never the token, never the plaintext.
- The key lives **outside** the database backup. The runtime-config backup carries ciphertext (decision 21), so a restore needs the same key — document that pairing.

### 7.4 How the convention stays true

CI enforces both directions, which is what makes the convention worth having:

- every `*_encrypted` column is `String(n >= 64)` and appears in no Pydantic response model and no export header;
- the list of columns that *must* be encrypted is explicit, so a future plaintext `child_name` fails;
- after an import, a raw `SELECT` of the column does not contain the name;
- the admin participant search ([api.py](../../backend/src/trac_timeuse/api.py)) does not add an `ilike` on an encrypted column, which would silently match nothing.

### 7.5 Consequences of one shared key

- The KI can decrypt the database, not only the roster. Accepted: they operate the server and are the data controller. It also gives them a way to verify their roster arrived intact.
- Because they hold the key and run the deployment, they can also *detect* a broken key themselves — which is why the admin check in §7.6 is the mitigation that matters.
- The same custody is the risk: without the key, every name is unreadable. Mitigable by re-uploading the roster, which is why import must stay idempotent.
- Our obligation narrows to the surfaces *we* generate: logs, the admin audit log, exports, error messages and the runtime-config backup. None of them may carry a name or a token.

### 7.6 Admin check (required)

A wrong or missing key must be found **before** a parent hits it, not by a parent. Because the fallback is useless to them (see below), the check is the primary defence, not a nicety.

- **A diagnostics check in the admin interface** — a section on [admin_tools.html](../../backend/src/trac_timeuse/templates/admin_tools.html), backed by a super-admin endpoint: how many keys are configured (count only, never values), how many sampled `subject_name_encrypted` rows decrypted, how many failed, and which participant ids failed.
- It samples a bounded number of rows (e.g. 20 across studies) and never prints a name or a token. It never raises on a decryption failure; it reports counts and the ids.
- It is what an admin runs after a key change, a restore or a redeploy. No stored state, no background job.
- **No silent fallback**: showing the bare pid instead of the name does not help a parent tell twins apart, so a key problem must surface as an error and an admin warning, not as a degraded page that quietly removes the only thing distinguishing the two questionnaires. The exact status code/message is still open (§9.14).

Implementation note: `cryptography` has been a runtime dependency of [pyproject.toml](../../backend/pyproject.toml) since the proxy work landed.

## 7a. Participant identity: the alias and the supplied id (2026-11-30)

Decided in 29–37. The KI's requirement is absolute: **their ids must never appear
in a URL**, not even to the participant herself. The app is nonetheless a
general-purpose product, and other deployments legitimately expect the id they
assigned to be the id they see. Both are true, so the identity is split and the
choice becomes a per-study policy.

### 7a.1 The two identities

| Column | Meaning | Appears in |
| --- | --- | --- |
| `participant_id` | the **app key** — random 25 characters under `alias` policy, the supplied id under `as_supplied` | URLs, API paths, server logs, error messages, every operational row (`activities`, `sessions`, `messages`, `ux_events`, `proxy_participant_id`), AAD binding |
| `supplied_participant_id` | the id from study setup, when one was supplied; `NULL` for open studies | exports, the invitation-link file, the admin view behind auth |

The invariant worth memorising: **`participant_id` is what a URL may contain;
`supplied_participant_id` is what a human recognises.** Code must use the second
name for the second meaning — the same rule that `search_terms` now enforces for
the activity `label`.

### 7a.2 Where each one goes

| Surface | `alias` | `as_supplied` |
| --- | --- | --- |
| `?pid=` in the participant's link | alias | supplied id |
| API paths/queries from the browser | alias | supplied id |
| Server logs, error messages, audit log | alias | supplied id |
| External-task launch/return URL | alias | supplied id (today's behaviour) |
| DB rows (diary, session, messages, ux events, family link) | alias | supplied id |
| Invitation-link CSV | `supplied_participant_id, participant_id, invitation_link` | same columns, ids equal |
| Analysis exports and the extraction API | `participant_id` + `supplied_participant_id` | same two columns, values equal |
| Admin search by supplied id | server-side POST lookup, redirected to the alias-filtered page | n/a |

### 7a.3 Why `alias` is the default

Today a closed study authorises on the URL token alone, so a participant id like
`john` lets anyone enumerate `?pid=anna`, `?pid=bernd` and read or edit those
diaries. Pseudonyms by default close that hole instead of adding one; a study
whose integrations depend on the supplied id makes a visible, explicit choice
to set `as_supplied`. That mode surfaces the risk where an operator will see it
— the admin attention list already has a mechanism — when a supplied id is
short or low-entropy. Because the policy is immutable once participants exist,
the default is the only chance a study gets to be safe by accident.

### 7a.4 Guards that make the setting safe

- **Immutable once a participant exists** (32). Config import, runtime-config
  import, the CLI and the admin API all refuse a change; a manual database edit
  is the unsupported escape hatch, and it also has to re-encrypt AAD-bound
  ciphertext.
- **Open studies reject a non-`alias` policy** (33); they never replace an
  incoming `pid`.
- **Re-upload matches on `supplied_participant_id`** and keeps the existing
  alias, so a second roster upload neither orphans AAD-bound ciphertext (28) nor
  invalidates links already mailed out.
- **All four identity entry points alias supplied ids**: proxy roster upload,
  self-report upload, config `study_participant_ids`/`tud studies import`, and
  the admin paste/API. Everything downstream — exports, links, admin, session
  keys — reads whichever value the column holds and needs no policy branch.
- **Both modes are tested**, and the export column set is asserted once for
  both (36).
- **The alias is not derived from anything.** It is random, stored, and never
  recomputed, so restoring a database backup restores the links with it — no key,
  no salt, no configuration involved (this is what rules out the encrypted-alias
  option in 7a.5).

### 7a.5 Considered and rejected

- **An encrypted alias** (the first suggestion in #168). It makes every URL
  depend on the key set, breaks on rotation and needs the key to restore a
  backup, to buy nothing: the alias has to be *stable and opaque*, not
  *reversible*. A random value is strictly better (30, and #168's own note).
- **One identity everywhere (the status quo for self-report studies).** Simplest,
  but violates the KI's requirement outright and keeps guessable links.
- **Dual resolution**: accept either the alias or the supplied id in
  `/participants/{id}/…`. It would let an external system keep using its own id
  in a return URL under `alias` policy, but it doubles the identity space,
  needs a resolution order, and quietly re-admits the institute's id into URLs.
  The explicit per-study policy is easier to explain in a runbook.
- **Analysis exports staying pseudonymous, with a separate mapping export.** It
  would keep an emailed analysis file unlinkable, but adds a join to every
  analysis and a second artifact to guard. Rejected in favour of the fixed
  two-column shape (36). Accepted consequence: an analysis export is
  re-identifiable, which is acceptable because the recipient is the data
  controller.
- **Conditional export columns** (supplied id only under `alias`). Rejected: a
  shape that changes with a study setting is the worst option for scripts.

## 8. Enforcement and security requirements

1. **Subjects cannot act as respondents.** Every place that resolves a participant id must refuse a participant that is a subject in a proxy study — for reads and writes. That is **three** places, not one: `get_participant_context` (the diary and session routers, and through `require_participant_session` also consent, instructions, client-info, skip, submit and the external-task confirm/launch endpoints), plus the two bootstrap endpoints that authorize inline from a `participant_id` **query parameter** and never touch the dependency — `GET .../study-config` (which also returns `participant_display_name`) and `GET .../activities-config`. Acceptance criterion: *a request carrying a child's participant id can neither read nor write that child's diary* — including its name via study-config.
2. **The subject of a write is server-side state.** The client never sends "which child": the server derives the active subject from the parent's link plus the children's completion state (§0). Credential and data identity are deliberately separate — the credentialed participant is the parent, the owner of the diary rows is the child — and so is the write target: diary data goes to the child row, family state (consent, instructions, deadline) to the parent row, and the participant session is keyed by the **credential** so it does not flip when the sequence advances.
3. **Children get no invitation link.** Necessary but not sufficient on its own — point 1 is the enforcement.
4. **Proxy studies are never open**: `allow_unlisted_participants = false` and `is_listed_publicly = false` must be validated at config-import time, not merely defaulted, since an unlisted id currently creates a stand-in participant context in [participant_context.py](../../backend/src/trac_timeuse/api_deps/participant_context.py).
5. **Deadline is enforced server-side**: saves after the deadline are **rejected** (not accepted-and-flagged). The check belongs next to the existing collection-window check and must use the same UTC-normalizing helpers (`coerce_utc_aware`, `to_utc_naive` in [utils.py](../../backend/src/trac_timeuse/utils.py)).

## 9. Open questions for the next discussion

1. ~~**How to store an encrypted name**~~ — decided 2026-11-27 (§7): explicit `subject_name_encrypted` column, `_encrypted` suffix convention, one crypto module, one resolver, CI-enforced; no silent fallback when the key fails (25).
2. ~~**1:n vs n:m**~~ — KI confirmed **1:n**: one parent per child.
3. ~~**End text for a mixed family**~~ — decided 2026-11-27 (23): thank the family once, no details, no skipped variant.
4. ~~**Wide vs. long CSV**~~ — KI confirmed **long format** (`parent_id, subject_id, subject_name, latest_possible_submission_at` since 2026-11-30, decision 26), one row per child. The model must therefore support N children, not two named slots; the import groups rows by `parent_id`.
5. ~~**"Unfinished child"**~~ — resolved 2026-11-27 by decision 17: finished means `study_submitted_at` is set, by submit or by skip; a skip closes every unfinished child.
6. **Re-upload that removes a child**: unlink vs. delete that child's research data.
7. ~~**Where the deadline lives**~~ — the **parent row**, one value per family (decided 2026-11-27, implemented), stored encrypted since 2026-11-30 (27). Remaining: does the deadline also block family-level actions (consent, instructions, the template copy), and is it editable in the admin UI after import?
8. **Client behaviour at the deadline**: the hard stop is decided (16); still open are the error code, the localized message, and whether the family sees a distinct "deadline passed" page instead of the generic study-ended one.
9. **`response_type` in the science CSV**: derived from `allows_proxy` (cheap, cannot drift) vs. recorded at submission time (audit-proof). Leaning derived.
10. **Does the deadline replace or narrow the study's collection window?** Both exist, so the effective end is the earlier of the two. Still to state: which check runs first in `study_availability` (a family deadline is more specific than "the study is over" and should probably win for the message), and whether the client needs a separate unavailable reason for it.
11. **Study-text placeholders**: `{display_name}` already works. Do we need additional placeholders (e.g. a per-child label on the day view), or is `{display_name}` enough for v1?
12. ~~**Template copy**~~ — decided 2026-11-27 (18): one server-side action, copies the previous child's whole questionnaire, **no marker**. Open sub-question only: is it offered exclusively when the target child's diary is still empty, and is it a one-time offer or repeatable until the parent saves something of their own?
13. ~~**Crypto format contract with the KI**~~ — **closed 2026-11-30** (26): the file arrives in plain text, so there is no foreign producer and no format to agree on. The envelope is ours (§7.3). This unblocks the roster importer, which the earlier plan had waiting on that email.
14. ~~**Missing or wrong key at runtime**~~ — decided 2026-11-27 (25): no silent fallback; the admin check (24, §7.6) is the defence. Remaining detail only: the exact status code and message the participant sees.
15. ~~**Does the KI accept "one link per family, for the parent"?**~~ — yes
    (35, and consistent with 5). Follow-up that is not a design question: the
    onboarding instructions have to say it explicitly, because a per-child link
    is what a naive reading suggests.
16. ~~**Which column name do their files use for the institute id?**~~ —
    settled 2026-11-30: the code and every export call it
    `supplied_participant_id` (37), because the app is general-purpose and must
    not name one institute. The self-report upload accepts `pid` or
    `supplied_id`; the proxy roster keeps `parent_id`/`subject_id`. All emitted
    files use `supplied_participant_id`.
17. ~~**What happens to `tud roster encrypt` and any already-sealed roster?**~~
    — done 2026-11-30: the command and `decode_incoming` are removed, and the
    fixtures under `backend/testdata/proxy/` are plaintext. A file in the old
    sealed shape is refused by the missing-`subject_name` header rather than
    imported as a roster with no names.

## 10. Out of scope for now

- Generic per-user custom-field store with per-language labels.
- Per-day custom descriptions ("this day belongs to child X").
- Per-study export opt-in for personal fields beyond the fixed name/deadline columns.
- Multiple respondents per child (n:m) — KI confirmed one parent per child (decision 2/§3.3).

## 11. Housekeeping

- The identity split uses Alembic revision `0030`; forward-only migration tests live in `backend/tests/migrations/` ([test_backend_migrations.sh](../../test_backend_migrations.sh)). The 1.0 baseline is `0029_encrypt_proxy_deadline`; 0030 is additive, so it does not move the baseline.
- The issue body should be rewritten once §9 is resolved (Problem / Decision / Data model / Non-goals / Open questions), replacing the `users`/`responses` vocabulary with `study_participants`/`activities`. That rewrite should also close sub-issues [#163](https://github.com/dfsp-spirit/trac/issues/163)–[#166](https://github.com/dfsp-spirit/trac/issues/166) or fold them into the new text: they still use the dropped `users`-table vocabulary.
- Still open: §9.16 (file header names for the institute id), the onboarding wording follow-up in §9.15, and the remaining detail items in §9.
