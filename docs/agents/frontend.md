# Frontend Agent Documentation

## Tech Stack & Architecture
- Pure ES-module JavaScript frontend. No React, Vite, Webpack, or runtime
  bundling toolchain in delivery.
- Static HTML/CSS/JS served by the deployment stack from `frontend/src/`.
- Architecture is enforced by `frontend/tools/check-architecture.mjs` (D33): only
  `js/data` may call `fetch`, imports point downwards, files stay under the line
  caps, and only the allow-listed modules `ui/dismissedMessages.js` and
  `ui/devicePreferences.js` may touch device storage.
- The diary shows one timeline over 24h; the time grid is per study
  (`time_step_minutes`, default 10) instead of a fixed 10-minute step.

## Configuration & Integration
- The single settings file is `frontend/src/js/config.js`, copied per
  environment from `dev_tools/*/frontend_settings/config.*.js`. It carries
  `apiBaseUrl`, the relative `localesUrl` and `assetsUrl` (help screenshots),
  the supported languages, `multiTimelinePolicy` (`ignore` | `merge` | `error`,
  default `ignore`) - a safety net for an imported legacy config that still
  defines two timelines - and `supportContact` (shown if the app cannot start).
  Every shipped study is single-timeline: the app reads
  `GET …/diary?timelines=resolved` and sends `timeline_key` with every create.
- **The config contract is enforced, not assumed.** `domain/config.js` declares
  the required and optional keys (mirrored in `src/config-manifest.json` for the
  backend; a unit test keeps them equal). `main.js` validates once before wiring;
  a missing required key renders the startup-failure panel instead of a blank
  page, a missing optional key is a `console.warn` and a documented degradation.
- **Startup failures are visible.** `js/boot-guard.js` is a classic script (no
  imports, no `window` globals) loaded before the module. It listens for
  `error`/`unhandledrejection`/`trac:boot-failed` and reveals the red panel, and
  removes it when `ui/startup.js` dispatches `trac:ready` after the first screen.
  This is what makes a module that throws during evaluation - the failure that
  once left a bare HTML shell - explain itself. The text is hard-coded English
  plus German: the locale files may be what failed. Keep the guard in the
  minified build as a separate file (`tools/build-minified.mjs` copies it).
- **The contact page (issue #193)** is an in-app dialog (`ui/contactDialog.js`,
  opened from the menu via `ui/contactEntry.js`), not an external link. It
  renders `study_contact_email` + `study_contact_note` (study team) and
  `support_contact` (deployment technical support) from the study-config
  payload; the role texts and the "write to both" hint are app locale strings.
  Visibility and section rules live in `domain/contact.js`. The menu entry is
  hidden when neither address is configured.
- Backend API is typically mounted under `/api` (or deployment-specific
  prefixes).
- Participant context is URL-driven (`study`, `pid`, optional `lang`), not
  login-driven. The stage is re-read from the server on every load (D37).

## Welcome page and stage timing

- The first stage for a participant who has not started is `welcome`
  (`views/welcome.js`, styled by `styles/welcome.css`). It uses the shared page
  frame as a centred title page: a welcome heading and thank-you line, the study
  title and localized description between two thin rules, a conditional
  **What’s next** ordered list built from the study's consent, instructions and
  external-task settings, and one primary **Start** action. A study with only
  the diary keeps a single short sentence instead of a one-item list. The study
  description is body text,
  not a heading, so the page keeps one `h1` and the study title is its `h2`.
  The global footer is unchanged: desktop shows it, phones use the menu.
- Start calls `api.startStudy()` and re-asks the stage machine. The server owns
  the latch, so a reload or a reopened invitation link cannot show the page
  again.
- `ui/stageEntry.js` reports the first render of welcome, consent, instructions
  and diary to the server, fire-and-forget. A lost timing hint never blocks a
  page; the server keeps only the first timestamp per stage. `ui/stageRenderer.js`
  holds the non-diary stage views so the stage machine stays under its size cap.

## Inactivity timeout (opt-in)
- The study-config payload's `inactivity_timeout_minutes` defaults to `0` (off). When it is
  greater than zero, `ui/boot.js` starts a server session before an external-task
  return is redeemed; `ui/shellChrome.js` arms `ui/sessionLifecycle.js`.
- The lifecycle is invisible: one `setTimeout`, activity listeners
  (`pointerdown`, `keydown`, `touchstart`, `wheel`, `scroll`) and a throttled
  `POST /session/touch`. There is deliberately **no countdown, progress bar or
  seconds display**; a ticking clock pressures participants and costs timeline
  space.
- Visible hints are static and never tick. The consent and instructions pages
  carry an app-owned note above their actions (`ui/inactivityNote.js`, rendered
  from `diary.session.idleNote_one/_other`), framed so it reads as the app's
  voice and not as part of the study's Markdown. The drawer keeps `#session-note`
  for the timed stages. They name the duration but do not update.
- On expiry the app calls `DELETE /session` best-effort and uses
  `location.replace` to `timeout.html?lang=…` (plus the study's optional
  `inactivity_page_custom_text` as `text`). The page is a separate entry point
  (`js/timeout-main.js`), has no shell and no API bootstrap, receives no study or
  participant identifier, and contains no invitation link. It renders the custom
  text as plain text via `textContent`, and hides the built-in invitation hint
  when a custom text exists: the study's message is the whole message, and
  showing both repeated the same instruction.
- The server is the authority. A `401` with `session.required`,
  `session.expired` or `session.invalid` calls `chrome.expireSession()` through
  the `onSessionExpired` API hook, so a direct request or a cookie cleared in
  another tab still ends the app.
- A write refused because the study is not collecting answers `403
  study_unavailable` with `detail.reason` (`paused`, `not_started` or `ended`).
  The `onStudyUnavailable` API hook re-reads the stage, so the participant lands
  on the reason-specific unavailable page instead of a diary that keeps
  rejecting saves (the mobile panel dialog is closed first). `ui/messages.js`
  maps the same reason to the in-form notice, and a proxy family's
  `deadline_passed` has its own text.
- The timeout is a privacy guard, not authentication: reopening the invitation
  link starts a new session. Cookies are required; with `0` none are used.
- The timed fixture is `newui_17_timeout` (`backend/studies_config_new.json`):
  open, so any pid is accepted, but **not publicly listed**, 20 minutes, with its
  own `inactivity_page_custom_text`. The open *pilot* study deliberately runs at
  `0`: it is the study used for debugging on the dev stack, and a session that
  ended after 20 idle minutes meant every return to the app started on the
  timeout page. Do not re-enable it there; use the fixture for the feature (a
  runtime-settings change on the pilot is reset by the next
  `tud studies import`, which applies the config). `tests/e2e/timeout.spec.js`
  drives the fixture, and its last case is the `0` behaviour itself
  (`newui_06_diary` never redirects).
- `ui/sessionLifecycle.js` keeps all DOM and timer access; `data/request.js` owns
  the session-error hook and the `credentials: 'include'` fetch.

## Usability signals
- `frontend/src/js/domain/uxEvents.js` holds the rules (which events exist,
  which properties they may carry, query folding, load-id shape);
  `frontend/src/js/data/signals.js` is the transport (buffer, 15 s flush,
  `sendBeacon` on `pagehide`); `frontend/src/js/ui/formVisit.js` reports how
  one activity-form visit started and ended.
- **Nothing is collected unless the study opts in** (`save_ux_events` in the
  study config) **and**, for a consent-requiring study, the participant
  consented - the same gate as browser identification (D38). The tracker starts
  silent, and a session that loses consent clears its buffer.
- The `load_id` is a random UUID per page load, kept in memory only (no device
  storage, D33), and is only used to count distinct visits on the admin page.
  Never persist it, never derive it from `pid`.
- Sends are fire-and-forget: no await, no retry, no user-visible error. A
  signal is never worth a lost diary. Properties are filtered against the
  allow-list client-side too, so a stray one never leaves the browser.
- `activity.form.opened` without a matching `activity.form.closed` is the
  "left mid-entry" signal - that case only exists on the client, which is why
  the panel reports the pair rather than only the completed saves.

## Participant feedback (opt-in, issue #186)
- `frontend/src/js/domain/feedback.js` owns the rules: `canGiveFeedback`
  (study flag + `stage === 'diary'`), the closed category set and the payload
  builder. `ui/feedbackEntry.js` wires the menu entry and the desktop top-bar
  button; `ui/feedbackDialog.js` is the dialog.
- The menu entry exists on every surface; the top-bar button is desktop-only
  (`topbar.css`), the same pattern as help. Nothing depends on
  `allow_skip_timeuse` or `save_ux_events`.
- A submission carries no participant id, but a fresh `client_uuid` per attempt
  (retry-safe) plus coarse context (stage, viewport class, language, app
  version). The dialog says the text is stored without the participant id and
  asks for no personal details.
- The message needs `MIN_FEEDBACK_MESSAGE_CHARS` (10) after trimming. The send
  button stays pressable but is `t-btn--secondary` until then; pressing it shows
  the inline `[role=alert]` complaint and marks the field invalid, and both are
  withdrawn as soon as the text is long enough (the button becomes
  `t-btn--primary`). `categoryHintKey()` picks the topic's question shown above
  the text box; the server enforces the same minimum.
- Failures use `describeError`; a success closes the dialog and shows the
  `diary.feedback.thanks` toast.
- An **empty** diary shows an unobtrusive toast after three minutes of *visible*
  time and at least one interaction: "Not finding what you need?" with a **Give
  feedback** action that opens the same dialog with `source: "prompt"`. It is a
  toast, not a modal, never stacks over an open dialog or while the activity form
  has focus, and shows at most once per page load. `domain/feedback.js`
  `shouldPromptForFeedback` owns the rule; `ui/feedbackEntry.js` owns the timer.

## Defaults for a new entry
- Every way into the form resolves its start through `ui/entrySlot.js` +
  `domain/suggestSlot.js`, never through a stored constant: the day the
  participant is looking at, the minute under the top bar (or the end of the
  entry just saved, for "save and add another" where the form covers the
  timeline), moved into the next free minute, lasting
  `DEFAULT_DURATION_MINUTES` (60) or until the next entry, whichever comes first.
  A clicked gap is the one exact range - it is a one-shot claim, so a click that
  was not used cannot pre-fill a later, unrelated entry (that snapshot was why
  the desktop column used to open on Monday 08:00).
- A default must never silently overlap: an hour that does not fit is shortened
  to the free block, a block shorter than one step is skipped, and only a day
  with nothing free falls back to a short slot at the anchor (the neighbour hint
  then explains the overlap). Cross-midnight entries block the morning after
  them, because the computation runs on the absolute minute axis.
- `suggest-slot.test.js` pins the ladder and `entry-defaults.spec.js` pins the
  wiring (day in view, no overlap, "add another" continues).

## Start and end time in the activity form
- Both bounds are native `<input type="time">` fields (`ui/timeRange.js`): a
  segmented, typeable field on desktop and the OS picker (Android dial, iOS
  wheel) on phones. Do not replace them with a `<select>` of times again - a
  144-entry list was the old shape and is the one pattern no calendar app uses.
- **Rare fallback:** the menu toggle `Enter times by typing` (`ui/typedTimeEntry.js`)
  switches the two fields to plain text inputs (`inputmode="numeric"`, accepts
  `08:30`, `8:30`, `0830` via `domain/time.js#parseTypedClock`), with a visible
  format hint and `time.invalid_format` refusal. The preference lives in
  `ui/devicePreferences.js` (`localStorage`, survives reload), is read when the
  form opens, and never adds a control to the form itself. The native picker is
  the default; support can point a participant to the menu when a picker is
  broken.
- The control shows a time of day, so `domain/time.js#resolveRangeEnd` decides
  which day the end belongs to: a clock that is not after the start is the next
  day. Equality is a deliberate 24-hour entry (a whole day), which the duration
  line shows as such.
- `step` is the study's grid (`domain/timing.js`, from `diary.study`): a typed
  value that lands between steps is snapped on commit (`snapMinutes`), and
  `validateActivity` would refuse it otherwise. The minimum length is a second
  setting (`min_duration_minutes`), so a 5-minute grid can still keep 10-minute
  blocks. Both are only configuration: the backend stores whatever minutes it is
  sent, and the client is what enforces them.
- 24-hour display is our own text (timeline, duration, review). The picker itself
  follows the **browser UI language**, so a device whose browser runs in English
  renders AM/PM; there is no attribute that forces 24h on a native time field.
- One line under the fields carries what the two values mean:
  `22:00 – 00:30 · 2 Std. 30 Min.`. The range is formatted by us in 24-hour form
  (the picker may show AM/PM on a 12-hour device), the `(next day)` marker
  appears when the end crosses midnight, and the duration follows. Both parts are
  `nowrap`, so a cross-midnight entry wraps *between* them and never inside
  "2 Std. 30 Min.". `endInput`'s `aria-describedby` points at that line. The last
  day keeps its hint that activities end by midnight.

## Catalogue categories (`ui/activityList.js`)
- The catalogue is a flat list of activity rows grouped by the study's own
  category names, with no accordions (D29/D30): every activity stays one scroll
  away.
- **The category header is a section bar, not a caption.** Ink text (not
  `--ink-muted`), weight 700 at the unchanged 0.875rem, a 3px bar on the start
  edge (`inset` shadow) and a rule under the line; sticky at the top of the
  panel body, so the current category stays visible while its rows scroll. The
  bar/rule/contrast is what makes the groups readable next to 30+ rows that each
  carry a strong colour swatch - do not reintroduce size as the hierarchy.
- The row count sits on the right while browsing and is `aria-hidden` (the list
  itself carries that fact for assistive tech). It is **omitted while
  searching**: a hit count would read as the size of the category.
- Vertical budget: the header keeps the line box the old caption had (one line,
  two for the longest German names at 380px) plus one 8px gap between groups;
  `tests/components/activitylist.spec.js` pins the height, the sticky offset
  and the count rules.
- **A row says on its end edge what the form will do next**: `›` for rows with
  sub-activities, `✎` for rows that cannot be saved without the participant's
  own words, `⟳` for a frequency choice (see the frequency section). A row is a
  custom input itself, or a child row that is one; a parent whose *every*
  sub-activity asks for text carries the pencil too, because the choice then only
  picks the prefix. A mixed parent asks after the choice, which the chevron
  already announces, so it stays unmarked. All three are `aria-hidden`
  decoration: `tests/components/activitylist.spec.js` pins which rows get the
  pencil and that it sits on the trailing edge.

## Search and match ranking (`domain/activityMatch.js`)
- Searching is plain substring matching on case-, accent- and `ß`-folded text,
  because the strings are the study's own translations. `fold()` is the single
  place that normalises them, and the backend's duplicate check uses the same
  rule, so "Weiß nicht mehr" and "weiss nicht mehr" are the same term.
- The flattened catalogue keeps its searchable strings **apart** (`foldedName`,
  `searchTerms` as authored phrases and folded per match, `foldedExamples`,
  `foldedCategory`) instead of one concatenated haystack. That is what lets the
  matcher say *why* a row matched (`SearchHit.source`) and rank accordingly.
- **Ranking is by source first**, then word-start, then position, then
  alphabetical: `name` (the visible title) beats `term` (an authored
  `search_terms` phrase), which beats `examples`, which beats `category`. An
  alias can never push a row with an obvious title down the list - the defect a
  concatenated haystack produced, where "essen" put an alias-only row above one
  whose name contains the word.
- A word start is the string start or any non-word character before the match,
  so "telefon" starts a word inside "Soziale Kontakte (Telefon, Zoom)" and a name
  with punctuation is not ranked worse than an alias written without it.
- A sub-activity that matches by `name` **replaces** its parent row (the child is
  the row the participant reports). A sub-activity's `search_terms` make it a hit
  in its own right, with `source: 'term'`.
- `ui/activitySearch.js` keeps the catalogue shape (`flattenCatalogue`) and
  re-exports the matcher, so the parser and the lookups stay in one place while
  the pure text logic sits in the domain. `tests/unit/activity-search.test.js`
  pins the source ranking, the punctuation word-start and the child behaviour.
- A hit keeps the authored phrase that matched (`SearchHit.matchedTerm`, set for
  `source: 'term'` only). `ui/activityList.js` renders it in the row's existing
  hint line (`diary.panel.matchedTerm`, localized) ahead of the parent/examples
  hint and joins them with ` · `. A term is invisible by design, so this is the
  only way a term-only row can explain itself; the line is clamped to one line
  (`--match`) so an alias never pushes the row past the list's two-line height.
  `source` is otherwise only a sort key.

## Custom input (free text) in the activity form
- `is_custom_input` is a property of a catalogue **row**, and a sub-activity is a
  row. The pilot study's "Sport in Innenräumen (z.B. Schwimmen, Kurse)" is a
  child of "Sport & Bewegung (Außer Haus)" that asks for the participant's own
  words, so the form has to look at the *chosen* row, not only at the parent:
  `flattenCatalogue()` keeps the flag per child (`children[].customInput`) and
  `renderActivityForm` shows the text field only while a custom row is selected
  (`customTarget()`), toggling it on the child select's `change`. Dropping the
  flag in `flattenCatalogue` is what silently turned those sub-activities into
  plain ones.
- The typed words are appended to **that row's** name ("Sport in Innenräumen
  (…): Yoga") and the row keeps its own `activity_code`, with the parent in
  `parent_activity_code` - the same compose/split pair (`domain/activityName.js`)
  the parent-level custom input uses, so an edit never doubles the prefix.
- `recentEntries()` keys a custom row by the typed text, per row: two texts are
  two shortcuts, and the "used recently" chip prefills the field. A custom
  sub-activity is such a row too, which is why the text is read with *its* name
  as the prefix.
- How many shortcuts the row shows is the study's `num_recent_activities_shown`
  (default 5), delivered in the diary payload under `study`; `0` hides the
  section entirely. The client never hard-codes the number.
- `custom_input_question` (optional, per row) replaces the field's label:
  "Paid work" asks "What is your job?", a gaming child asks "Which game?".
  `flattenCatalogue()` carries it as `children[].customInputQuestion` /
  `customInputQuestion`, and `createCustomField()` sets the label from the
  *currently selected* row in `sync()`, falling back to `diary.form.what` when
  the row names none. It is a label, not a placeholder: the prompt stays visible
  while typing and is the input's accessible name. The backend rejects the field
  on a row without `is_custom_input`, so the config cannot promise text the form
  never asks for.
- `activityform.spec.js` mounts the form with a custom sub-activity and pins
  visibility, the composed name, the refusal without text, the search prefill,
  the edit round-trip, and that the label follows the chosen row (own question,
  fallback, hidden for a plain row).

## Frequency options in the activity form
- A catalogue row may offer "how often" answers (`frequency_option_sets` in the
  activities file, referenced by `frequency`); the resolved list reaches the
  client as `frequency_options` and is stored per row as `frequency_key`.
- **Most activities must not pay for it.** `frequencyField()` returns `null`
  when the chosen entry offers nothing, so the form has no empty field and no
  extra gap. Only the handful of rows that really repeat less often get a
  control.
- **It shares a line with its label and sits under the day.**
  `t-field--inline` (label left, select right) is one 48px tap target; the
  stacked field it replaced was 104px, which pushed the dialog past the fold on a
  390x844 phone in create mode and turned the 38px a 375x667 edit form had to
  spare into an 18px overflow. "How often" and "which day" answer the same
  question, so the row belongs in the "when" fieldset directly below the day,
  not at the end of the form where it also made an optional field the last thing
  before the times.
- **The empty option says what empty means**: "Jede Woche (Standard)" /
  "Every week (default)" / "Varje vecka (standard)". "Nicht angegeben" read like
  missing data and invited a guess.
- **The answer stays visible.** A catalogue row that offers options carries a
  `⟳` marker (`ui/activityList.js`), and a saved entry shows its label on the
  timeline after the time range (`ui/timeline.js`, resolution via
  `frequencyLabelLookup()`; a sub-activity resolves through its parent, like the
  form's select). Without that, the field was write-only: stored, exported, and
  impossible for the participant to check. A row of 45 minutes or less (one line,
  time only) leaves it out; there is no width for it there.
- Tests: `activityform.spec.js` (absent without options, one-line layout under
  the day, default wording, save/edit round trip, sub-activity), `timeline.spec.js`
  (label shown, unknown key and missing catalogue leave it out, one-line rows),
  `activitylist.spec.js` (marker only on rows that offer options).

## Surroundings block in the activity form
- On a phone the panel is a modal that covers the timeline, so the one fact a
  participant cannot look up while choosing times is where the neighbouring
  entries end ("did I sleep until 6:00 or 6:10?"). `domain/neighbours.js` answers
  it from the same records `validateActivity` uses (the form builds `existing`
  once and passes it to both, so block and rule cannot disagree), and
  `ui/timeNeighbours.js` renders `neighbourRows()` under the time row as a
  description list: a muted label, then the value.
- **Why labelled rows instead of one sentence.** An unlabelled "Schlafen ab
  00:00 · Mittagessen ab 12:00" directly under the range being edited reads as
  another fragment of *that* entry - and the cross-day case ("… (Dienstag)") is
  the one where the reader most needs to know whose entry it is. Each row is
  therefore labelled `Davor` / `Gleichzeitig` / `Danach`, which gives the
  fragment an owner that cannot be the entry itself; the label comes from the
  row's `kind`, so a new kind needs a `…Label` locale key. Values stay
  sans-serif so the mono duration line above remains the only "this is my entry"
  element. Rows are chronological and independent: every applicable fact is
  shown.
- **Label or value, stated by weight and colour, not by punctuation.** A label is
  `600` at `--ink-muted` - the same weight cue the form's field labels use - while
  the value is `400` at `--ink`, so the fact stays the thing the eye lands on. No
  colon: that is the convention for an inline "key: value" run, whereas the
  aligned value column already states the relationship (and would widen the `auto`
  label column on a 360px phone).
- **Separated by proximity, not by a frame.** Three levels, and every gap states
  which level it belongs to: 8–12px inside the entry (inputs → duration line),
  24px before the surroundings block, 32px between the form's sections
  (`.t-form { gap }`, which also separates the error notice). A bordered box was
  rejected on purpose - `--line-strong` plus a radius is this design system's word
  for "notice that wants an answer" (`.t-notice`), and the block appears and
  disappears with the times, so an edge would flicker where a couple of text rows
  stay quiet. If more separation is ever needed, the next step is a 1px `--line`
  hairline above the block, not a container.
- **The block is the last child of the "when" fieldset**, after `endHint` (the
  last-day midnight note, which belongs to the entry). Otherwise the section would
  end with an entry-related hint glued under the context rows, and the context
  block would split the entry's own fields in two.
- **An overlap is a row, not a warning.** Music while cooking is data the study
  wants, so an overlap is stated in the same muted voice as the boundaries
  ("Gleichzeitig: Musik 21:10–22:00, 50 Min.") - no attention styling, and the
  boundaries beside it are not hidden. `max_overlap` is *not* a form validation:
  it only decides in `ui/nudgeController.js` whether an auto-suggested multi-day
  fill is worth proposing.
- **An overlap can be started from the activity it overlaps.** `ui/parallelAction.js`
  puts "At the same time…" on the edit footer when `max_overlap >= 2`; it opens
  the ordinary catalogue with the source's day and range carried into the form.
  `domain/parallel.js` decides whether a lane is free: the action is absent when
  the study records no overlap, and stays visible with the conflicting time
  named when the source range is already full. The catalogue keeps its own step
  (title and context change, back/Escape return to the source edit), and the
  visit is reported as `source: parallel`.
- **The same flow is offered while the entry is being created.** On a phone the
  edit panel is one tap further away than the save button, so the create footer
  carries "Save and add at the same time…" (`ui/activityFooter.js`): it stores the
  entry and continues in the catalogue with the range just saved. Because nothing
  is stored yet, the availability comes from `checkParallelForPending()`, which
  counts the pending range as one of the activities; the control is re-rendered on
  every committed time change and simply disappears while no sibling would fit.
  The write path stays in `ui/activityPanelForm.js` - the footer only reports the
  intent (`submit('parallel')`).
- **Desktop gets the same action on the block itself.** `ui/timelineItems.js`
  renders a small "Gleichzeitig" chip in the corner of a block when
  `domain/parallel.js#parallelAllowedIds()` says a sibling fits; it appears on
  hover and on `:focus-within`, so the keyboard reaches it right after the entry,
  and it is `display: none` below 1200px - on a phone it would sit on the tap that
  opens the entry, and the form footer already carries the action there. The chip
  is only rendered on two-line blocks: a one-line row (45 minutes or less) puts its
  time where the chip would sit, so hovering would hide the time behind it. Until
  the diary contains a parallel entry, hovering the block also reveals the
  explanation `diary.timeline.parallelChipHint`; once the timeline itself shows
  the result, the explanation is not rendered. It is
  a sibling of `.t-event__btn`, never a child (nested buttons), and the click is
  routed by `ui/panelController.js#openFromEvent` through `openParallel()`, which
  is the same flow and the same back stack as the footer action.
- **The arrow-key hint is tied to focus, not hover.** The keys line
  (`diary.timeline.nudgeHint`) rides in that same box, but only a block that has
  focus answers ↑/↓ and ⇧↑↓. Clicking a block opens its form and puts the cursor
  in it, so a hovered block promises keys that would land in the form's controls -
  the day `<select>` on a plain row, which then changes the day instead of moving
  the entry. A box that holds only the keys is `display: none` on hover for the
  same reason the chip has its own line: a dark corner next to "+ Gleichzeitig"
  reads like another thing to click. `timelineItems.js` adds
  `t-event-hint--keys-only` for that case; the stylesheet reveals both the box and
  the keys line on `:focus-within`. Guarded by `tests/components/timeline.spec.js`
  and `tests/e2e/shortcuts.spec.js`.
- **Every width gets an inline hint after the third entry.** `ui/diaryNotice.js`
  uses the space above the timeline once the diary holds a third entry, while
  the study allows an overlap, some entry still has a free lane, and no parallel
  entry exists yet: "Some things happen at the same time" names the route -
  open an entry, then choose "At the same time…" in its edit footer - and
  offers no button of its own. Between the claim and the route sits one italic
  example ("Listened to music while cooking? Used your phone on the tram?"),
  because the bare rule is abstract enough to be clicked away unread. Two
  entries are still the learning phase (the second is often sleep, where the
  prompt has an obvious "no"), and a one-tap
  shortcut would silently pick a source the participant never chose while
  hiding the permanent action it skipped. On desktop it complements the hover
  chip; both disappear once a parallel entry exists. The hint can be dismissed
  for the page, and `domain/parallel.js#hasParallelEntries()` is the shared
  "used once" test.
- An "An Schlafen anschließen (06:00)" chip sits under the rows when the start is
  within `SNAP_MAX_MINUTES` of the previous edge. The chip keeps the chosen
  length and only moves the start.
- **A neighbour on another day names its weekday before the time** ("Schlafen ab
  Dienstag 00:00"). A routine filled on all seven days puts the same activity on
  both sides of every entry, and a bare time read as today's midnight. The
  weekday comes from `describe()` in `ui/timeNeighbours.js`, which labels the
  neighbour with the same localized day name the day select uses; it precedes the
  time because that is how the phrase reads in all three languages. The same
  marker is applied to an overlap range that runs past midnight. A boundary on
  another day is reported but never offered as a "continue" chip, because the
  start field only spans the day being edited.
- The list is an `aria-live="polite"` region - not `role="status"`, which would
  replace the list semantics - so a screen reader hears it change. The block is
  hidden when the day around the range is empty, so an empty form gains no
  clutter.

## The desktop starter hint
- At 1200px and above the floating "Add activity" button is hidden and the
  activity panel is the only place to start. `ui/firstActivityHint.js` shows one
  short line above the catalogue while the diary is empty, hides it after the
  first saved activity, and remembers a dismissal through
  `ui/dismissedMessages.js` (a device-storage module). It is
  desktop-only: on a phone the FAB already is the call to action.

## Optional drag on activity edges (desktop)
- The rail's **Drag activity edges to change times** checkbox (`#drag-resize`,
  above "Copy days…") is off by default and stored on the device through
  `ui/devicePreferences.js` (`trac.preferences.v1`), mirrored into
  `store.dragResize`. It is only offered at 1200px and above; a submitted diary
  disables it and renders no handles.
- When it is on, `renderTimeline` (`showResizeGrips`) adds a `.t-event__handle`
  on each block's upper and lower border - siblings of the entry button, never
  focusable and `aria-hidden`. CSS shows them only for
  `(min-width: 1200px) and (pointer: fine)` and hides them in selection mode.
  A midnight-crossing entry gets only the handle whose real edge is on that day
  (head start, tail end).
- `ui/dragResize.js` owns the pointer gesture: pointer capture, live preview via
  `ui/dragResizePreview.js`, auto-scroll near the viewport edges, Escape to
  cancel, and suppression of the click that would otherwise open the edit form.
  `domain/resizeRange.js` snaps and clamps the proposed edge to the study's
  step, minimum duration, day bounds and the one-day maximum;
  `ui/dragResizeSave.js` then runs the same `validateActivity` path as the form
  and keyboard nudge, shows the usual refusal toast, and restores the block if
  the save is refused. The handles are a shortcut, never the only route: a click
  still opens the form and arrow keys still nudge the focused block.
  If the edit form for that activity is open while it is dragged (or nudged),
  `ui/editedActivitySync.js` refreshes its start/end fields and derived summary
  from the stored row on the panel's next `refresh()`, so the form and timeline
  cannot drift apart; an unrelated activity changing never overwrites the form's
  own unsaved fields.
- Guards: `tests/unit/resize-range.test.js`,
  `tests/unit/device-preferences.test.js` and
  `tests/components/dragresize.spec.js` (handle rendering including a midnight
  crossing, start/end drag saving, Escape restore, click suppression, mobile
  hiding).

## The compact day strip
- **What it answers.** On a phone the activity panel is a modal over the
  timeline, so while choosing times the participant cannot see the day they are
  placing into. `ui/dayStrip.js` draws it under the day select: light grey for
  "nothing recorded", the study's own activity colour where something is, and the
  range currently in the two time fields in the lane it would land in. It is a
  glance, not a reading surface - the surroundings block above still says in words
  what is around the range.
- **Percentages, not cells.** Measured on the real surfaces: 288 px for a whole
  day on the narrowest phone (320 px viewport, full-screen dialog), 347 px in the
  desktop panel column, 361 px on a 393 px phone. The shortest entry (the
  study's `min_duration_minutes`, 10 by default) is therefore **2 px** - the
  *step* may be 5, but it cannot produce anything shorter than the minimum. A segment is positioned as `start / 1440 * 100%`, so a boundary stays
  exact at any width and the component costs one node per activity instead of 144
  cells. Never add a gap between slots: at 2 px a 1 px gutter would be half a
  slot.
- **Rows follow the data.** Lanes are packed with `assignLanes(segmentsForDay())`,
  exactly as the timeline does, so a day with two overlapping entries grows a
  second row and the two views cannot disagree about what overlaps. The range
  being configured is packed *with* the stored activities, not appended as a row
  of its own: editing one of two parallel entries would otherwise draw three
  lanes and claim an activity that does not exist. `maxRows` exists only for a
  caller that cannot afford growth; the form passes nothing (dynamic).
- **The pending range is a bar, not an outline.** A minimum-length range is
  2 px wide (and `min-width: 2px` keeps it visible at a 5-minute step), so a
  1.5 px outline around it would be wider than the range itself. Its 4 px bar in
  `--ink` is unambiguous at any length and cannot claim an activity colour. The
  bar breathes between `--ink` and `--surface-300` (2 s, `ease-in-out`,
  alternate) so "this one is yours" needs no reading. The range is the full grey
  ramp on purpose: at 4 px tall - 2 px wide for a short entry - a one-step change
  is invisible, and the light end still sits below the row's own `--surface-200`
  track, so the bar dims instead of looking deleted. It is the app's only
  animation, and `base.css` stops it for `prefers-reduced-motion`, where the
  static black bar already carries the distinction.
- **`aria-hidden`.** Everything the strip shows is stated elsewhere in text
  (surroundings, duration line), and colour alone may not be the only carrier of
  information (WCAG 1.4.1), so it stays out of the accessibility tree and the tab
  order. An entry running past midnight is clipped at the day boundary, like the
  timeline's tail.
- **Reuse contract.** `buildDayStrip({ records, dayIndex, pending, maxRows })`
  returns a node and has no lifecycle; a caller rebuilds it when its data changes
  (the form does it from `refreshDerived()`, which already runs after every
  committed time or day change). The entry being edited is filtered out of
  `records` - the pending bar takes its lane, and drawing it twice would make the
  day look busier than validation sees it. The rail uses the plain
  coverage picture from `ui/coverageStrip.js` (`appendCoverageRuns`), the review
  the coloured one; do not fork either drawing code.
- Guarded by `tests/components/daystrip.spec.js` (arithmetic, lanes, clipping,
  bad colours) and `tests/e2e/day-strip.spec.js` (wiring, follow the fields and
  the day dropdown).

## "Also on other days?" is planned before it is saved
- A multi-day save is decided per day on the server (`day_label_indexes` in,
  `status` + `code` per day out), so the client cannot promise anything until
  the response. `ui/multiDayHint.js` runs the same plan
  (`domain/validation.js` `planMultiDayCreate`, the function the domain tests
  already pinned) while the form is open and states the outcome under the chips:
  "Wird an 3 Tagen eingetragen" or "Wird an 1 von 3 Tagen eingetragen ·
  Mittwoch, Freitag übersprungen". It stays quiet for one day (the everyday save)
  and when *nothing* lands - then the anchor day is invalid too and the form's
  error notice is the message that matters.
- The chips are deliberately **not** disabled for days that would be skipped.
  Whether a day can take the entry depends on the range being picked right now
  and on the other chips (a night spilling into the next morning can fill it), so
  a disabled chip would flip while the end time is still moving and could not say
  why. A day can be "full" for one range and free a minute later; naming the days
  and their reason reads better than a dead control, and it survives on a phone,
  where nothing has a tooltip.
- The toast after the save names the days, grouped by reason: "Nicht
  hinzugefügt: Dienstag, Mittwoch (Diese Zeit ist belegt), Donnerstag (Bereits
  eingetragen)". It used to print only the first skipped reason, which left the
  participant diffing the timeline to find out which days to redo
  (`describeSkipped()` in `ui/messages.js`).

## When a save is refused
- A refusal has to be noticeable **the second time**, which is the normal case:
  the participant presses "Add to timeline" again without having read the box.
  Re-setting the same strings was no change at all - no repaint, no movement, and
  `focus()` on the already focused notice is a no-op - so a repeat looked exactly
  like a button that had stopped working.
- `ui/formError.js` therefore marks the field a code names (`aria-invalid`, the
  `t-field--invalid` edge and label underline, `aria-describedby` pointing at the
  message) and focuses the *field*, not the box: on a phone that scrolls the cause
  into view and opens the keyboard instead of leaving the participant at the foot
  of the form. `fieldFor()` maps the domain codes onto the `Fields` the activity
  form hands over (`text`, `choice`, `day`, `start`, `end`); a range complaint
  marks **both** time fields, because either end may be the fix. A code that
  belongs to no field (`study_unavailable`, `deadline_passed`) keeps the old
  behaviour and focuses the box, which carries `role="alert"` so it is announced.
  The form's sub-activity select moved to `ui/childField.js` so the form stays
  inside the 300-line cap while it names its fields.
- Every attempt flashes the box once (`ui/attention.js`, class `is-pulsing`):
  600 ms of colour, no movement and no layout shift, restarted by removing the
  class, reading layout and re-adding it. Never an endless blink - that competes
  with reading the sentence and is a motion-sensitivity problem. `prefers-reduced-
  motion` is handled by `base.css`, where the focused, marked field says the same.
- The complaint is taken back (`error.watch(form)`) as soon as the field it names
  is edited. That is not live validation - nothing new is said, an old sentence
  is retracted, because it was true for the value that was submitted and a stale
  box makes the next refusal invisible.
- Dialogs reuse one alert per host: `notice.js`'s `showAlert()` replaces the
  previous box instead of prepending a second identical one (the skip and copy
  dialogs used to stack them on every failed send) and flashes it when it
  replaces one. `ui/toast.js` does the same for an identical message, which is how
  a repeated server refusal is usually reported.
- Guards: `activityform.spec.js` ("a refused save": field focus, `aria-invalid`,
  both time fields, focus on the box for a no-field code), `notice.spec.js` (one
  box per host, flash only on a repeat, no flash after the body was rebuilt) and
  `toast.spec.js` (an identical message flashes).

## Review before submit (D32)
- The topbar button is **"Prüfen" / "Review"**, not "Absenden": it opens the
  check screen, and the irreversible step is the primary button inside it. Two
  more ways in, so finishing never depends on finding one control: the progress
  line (desktop, `#progress-note`, a button whose visible summary stays its
  accessible name) and the drawer menu's "Tagebuch prüfen" (the phone's path).
- The review is a **week overview, not a second diary**. Each day is one compact
  row: label and state, the day's covered stretches as a strip, and - on open
  days with entries - the largest remaining hole. There is no per-activity list.
  That list repeated the timeline row by row and made the review a long copy of
  the page behind it (several screens on a phone); the timeline is already the
  detail view and *Ändern* opens it on that day.
- **The requirement is stated once, above the days** (`ui/reviewModal.js`,
  `renderLead`). Nothing else in the app names it: the rail and the progress line
  only say how far from it a day is. A study with `min_coverage` 0 still requires
  something on every day (`meetsRequirement` refuses a day without entries), so
  that case says "each day needs at least one entry" instead of implying that
  nothing is needed. The requirement names the minute figure beside the hours
  ("8 h (480 min)"), because the per-day state and the rail say how many minutes
  are still to add; those readouts stay in minutes, since a rail row is 260 px
  wide and "1 h 12 min" would wrap the day label. Recording two activities at
  once is taught in the diary only (the dismissible inline notice and the form's
  "At the same time…" control); the review does not repeat it, because nothing
  there records an entry. The lead belongs to the week and is hidden on the
  confirmation step.
- A strip runs **left to right**, unlike the diary's vertical timeline, so the
  list carries **one axis above the first day** (`ui/reviewList.js`, `dayAxis`):
  `formatClock` of 0, 720 and 1440 against the study's day start (04:00 / 16:00 /
  04:00 for a window starting at 04:00). It is `aria-hidden` like the strips;
  the lead's hint sentence says how to read the bars.
- Each day's picture is the **coloured, one-row-per-lane strip**
  (`ui/dayStrip.js`, `aria-hidden`), the same component the add-activity form
  uses - not the single-line coverage bar. At review size both scan equally
  fast, and the coloured one also says *where* the time went, which is what
  makes a day that looks wrong worth opening. `domain/review.js` therefore
  returns `records` for the whole week, with `toTimedActivity` applied once and
  the colour kept exactly as the study set it (no colour is invented). The state
  line still carries the meaning; `runs` stays in the model because "empty day"
  and the largest hole are computed from the merged stretches.
- `domain/review.js` returns `runs` and `largestGap` per day. The hole is the
  longest uncovered stretch of the day, **including a leading or trailing one** -
  an empty evening is exactly what the review should point at, which is why this
  is not `layoutDay().gaps`. It is shown only when the day is open, has entries,
  and the hole is at least `MIN_GAP_MINUTES`; an empty day says so in words and
  points nowhere.
- One column at **every** width. The old two-column spread existed to compare
  detailed day lists; with one strip per day a single column keeps all seven
  aligned, which is what makes the week scannable. The modal is the screen below
  1200 px and a centred card above it, but never a spread.
- **The skip route in the incomplete notice** follows the study settings:
  `showSkipInReview()` in `domain/skip.js` requires `allow_skip_timeuse` (and
  the diary stage), with `show_skip_option_in_review_screen` defaulting to true.
  Pressing the white/`--secondary` submit with open days shows the notice, and
  when the route is enabled it adds a short explanation plus a quiet ghost
  button (`t-review__skip`, `diary.review.skipHint`/`skipAction`) below the
  "Use Edit..." line. The button opens the existing skip dialog; cancelling
  returns to the review notice, and a successful skip closes the review before
  the stage refreshes. `shellChrome.canShowSkipInReview`/`openSkipDialog` own
  the wiring so the review modal never talks to the skip dialog directly.
- **The foot button follows readiness.** White (`--secondary`) while `canSubmit`
  is false - pressing it then is how a participant learns *what* is missing, so it
  stays enabled and the hint under it says "Noch nicht alle Tage sind
  vollständig." - and black (`--primary`) once every day meets its requirement.
  The focus logic targets the foot's first button, because an incomplete week has
  no `--primary` there at all.
- **Becoming ready is announced twice**, because nothing else on the page changes
  at that moment and the progress line does not exist on a phone:
  the banner in `#timeline-notices` (`renderDiaryNotice`, "Alle Tage sind
  vollständig" + the send button) and the top bar button, which turns black,
  changes its icon and says "Absenden" (`diaryView.renderCta`). Both read
  `progress(diary)` - the same numbers the rail and the submit gate use - so the
  cue cannot promise something the server refuses, and it reverts as soon as an
  edit opens a day again.
- The top bar label is written by `renderCta` and therefore carries **no
  `data-i18n`**: the translation pass would overwrite a state-dependent text with
  the static one. The label is refreshed before the state short-circuit, so a
  language switch on a ready diary switches "Absenden" / "Submit" too.

## Copying a day
- `ui/copyDay.js` is the seam (dialog + toast + undo), `ui/copyDayDialog.js` the
  markup, `ui/copyDayText.js` the two sentences, `domain/dayCopy.js` the rules
  (`ownCounts`, `copyableDays`, `planCopy`). The planner mirrors the server's
  `POST /day-copies`, so `tests/unit/day-copy.test.js` pins the answer without a
  browser.
- The source day is a **receipt block above the target grid**, never a chip among
  the targets: "where do I copy from" and "where do I copy to" must not be told
  apart by a border style. The source chip stays visible in the grid (the week's
  shape) but is inert.
- The target grid can show **one-click presets** (`ui/copyDayShortcuts.js`).
  A preset *replaces* the selection, never adds to it, and never selects the
  source day. The groups come from the study config (`day_groups`: `key`,
  localized `names`, and the `days` it contains), never from the weekday names:
  whether a study runs a Mon-Fri week, a Sun-Thu week or a school week is study
  content, and the app must not guess. The server resolves each group to day
  indexes, so the client never compares day names. The label is picked like
  other study content (`localizedText`: interface language, study default,
  English, then the first name); a study without groups gets no section, and a
  group whose days are all filtered out (e.g. only the source day) renders no
  button.
- A day with entries gets a **dot** on its chip, not a count - a number under the
  weekday reads as a duration. The count lives in the sentence under the grid,
  which names only the days that lose something: "Wird überschrieben: Mittwoch
  (2 Einträge)". The button carries the consequence too ("Kopieren und
  ersetzen"), and the toast afterwards offers an undo that restores the replaced
  rows - no confirmation dialog (D9).
- `copyableDays()` is deliberately **not** `daySummaries().hasData`: a day whose
  only content is the tail of the previous night looks filled but owns no rows,
  and there would be nothing to copy.
- Entry points: the "Tag kopieren" button in each day heading (`timeline.js`,
  rendered inert when the day owns no rows), "Tage kopieren…" under the day rail,
  and the same entry in the drawer menu for phones. All three open one dialog;
  only the source preselection differs.
- **An inert entry point is never silent.** `aria-disabled` (not `disabled`)
  keeps it focusable and announced, the reason is its `aria-describedby` text -
  never a `title`, which reaches neither phones nor keyboard focus - and
  activating it raises the same toast ("Es gibt noch nichts zu kopieren.") via
  `createCopyDay.open()`, which also refuses a heading that names a day with
  nothing to copy. The rail additionally shows the sentence in place while the
  whole diary is empty: that column has room, nothing below it moves, and the
  phone never sees it. A revealed line under a day heading was rejected - on a
  phone the heading is not sticky, so it would shift the timeline under the
  finger; on desktop it would grow a sticky header.
- Wording note: the sentence says "nothing to copy", not "no entries". A day whose
  only content is the previous night's tail shows a block but owns no rows, and
  telling that participant "this day has no entries" contradicts the screen.

## Selection mode (desktop only)
- `ui/selectionMode.js` wires the mode and its two dialogs; `ui/selection.js` owns
  the transients (the `client_uuid` set, the anchor, the `aria-pressed` state),
  `ui/selectionPaint.js` the per-day control, `ui/selectionPointer.js` the DOM
  questions (hit target, visual order, reveal), `ui/selectionWriter.js` the
  write/undo/toast bookkeeping, `ui/selectionTray.js` the chips/actions,
  `ui/selectionCopy*.js` the copy **and move** flow, `ui/selectionChangeDialog.js`
  the bulk type change, and `domain/selectionCopy.js` / `domain/selectionSet.js` /
  `domain/selectionChange.js` the rules. The copy side mirrors
  `POST /selected-copies`, so `tests/unit/selection-copy.test.js` can pin every
  overwrite decision without a browser; the change side mirrors
  `POST /activities/bulk-update` (one entry per row, so the same body is the undo).
- It is a **mode**, not permanent checkboxes: "Aktivitäten auswählen…" appears in
  the rail, and the mode is refused when `isWide()` is false (the rail is hidden
  below 1200px anyway). While it runs, block clicks toggle instead of opening the
  editor, the parallel chip and hover hints are suppressed (one action at a
  time), gaps are inert, and the day's own "Tag kopieren" button is hidden.
- The block itself is the hit target; a check mark sits at the leading edge of
  the title row (the corner belongs to the parallel chip, and a short block puts
  its time on the right). Selection is a **non-hue** signal: a white/ink inset
  ring plus the mark, so any study colour stays readable. `aria-pressed` carries
  the state for assistive tech.
- Three ways in beyond a plain click: **Shift-click** adds the range between the
  last click and the new one (additive, in timeline order), the pill in each day
  heading is a **button** that takes the whole day or gives it back (`3/5`,
  `aria-pressed` when the day is complete, and a desktop hover/focus hint showing
  its own `aria-label` action - "select all N activities on Monday" / "clear the
  selection on Monday"), and a chip whose activity repeats
  shows **+N**, which adds the other instances of the same code *and* name (a
  custom row keeps its own words, so it is its own activity).
- The tray's count line is count **and** total duration ("3 ausgewählt · 4 Std."):
  both questions matter for a time-use diary and the rail has the width. Clicking
  the timeline outside a block never clears the selection - losing a carefully
  built set to a stray click is worse than an extra "Leeren".
- The tray is pinned to the bottom of the rail (`position: sticky`), not a block
  that scrolls away with the day list: a count, one chip per selected activity
  (chronological, with a remove control and a click that scrolls/flashes the
  block), then the bulk actions as **peers** - "Auf Tag kopieren…", "Auf Tag
  verschieben…", "Aktivität ändern…", and a count-labelled **Löschen** last,
  which is the only one with a colour (danger). None of them is `--primary`:
  black means "you can proceed" everywhere else (the review foot, the CTA), and
  copy is no more of a next step than move or change - the two are the same
  dialog with the same effort, so emphasising copy only steered people to the
  variant that leaves duplicates behind. Deleting uses one bulk request and the
  existing Undo toast; no confirmation dialog.
- Copying keeps the source time of day. A free parallel lane is filled with no
  replacement; a full lane replaces only a target row the copy **completely**
  covers. A partial overlap is skipped and named in the preview, because trimming
  it would leave uncovered minutes (and could break a day's coverage). The
  confirm button counts the replacements, and the toast offers the existing
  copy-undo (remove created rows, recreate replaced ones).
- **Move** is the same dialog in the other mode: the request adds
  `move_sources: true`, the server copies *and* removes the sources in one
  transaction, and only rows that actually reached a target are removed - a
  target that refused a row leaves it where it was. The preview says so before
  the write, and the undo recreates both the replaced rows and the moved sources.
- The copy/move dialog marks a day that carries **nothing but the selection** as
  the source (inert chip, `aria-disabled` reason), and the study's `day_groups`
  render as one-click target presets that never include such a day. That is the
  same `ui/copyDayShortcuts.js` the day-copy dialog uses, now filtered by a list
  of days rather than one source.
- **Change activity…** writes one catalogue row onto every selected entry and
  keeps day and times. It reuses `ui/activityList.js`, so search, sub-activities
  and the custom-input marker behave exactly as in the panel; a parent with
  sub-activities must be resolved to one, a custom row needs words, and the
  frequency select appears only when the row offers options. Rows the server
  refuses (another timeline, a duplicate slot) are reported per row and left
  alone. The mode stays on after a change, and the undo sends each row's own
  previous identity back.
- A copy to exactly **one** target day flashes that day's row in the rail
  (`attention.pulse` + `t-rail-copied`; a still highlight under reduced motion).
  This is the "where did it go?" answer; the toast keeps its single Undo action
  rather than growing a "go there" button.
- Escape leaves the mode (the keyboard handler asks the screen first); "Fertig"
  and a successful copy/move/delete do the same. A submitted diary never offers
  it.

## Proxy studies: between children
- The server stage stays `diary` when one child is submitted and the next one is
  active. The client shows a **full between-children page**, not a dialog or a
  notice: the parent is moving to a new questionnaire and the previous one is
  already submitted and locked. `domain/proxyHandoff.js` decides (next child
  exists, `finished_count >= 1`, `active.has_entries === false`, child not
  handled in this tab); `ui/proxyHandoff.js` renders it with the same page frame
  as consent/instructions.
- The welcome page lists the family's children in roster order by name
  (`proxy.children`, names only - the list carries no ids).
- The page names the finished child and the next child, says the previous diary
  can no longer be changed, and offers **"Use <child>'s entries as a starting
  point"** or **"Start with an empty diary"**. The default text presents the copy
  as an adaptation task, not a shortcut. The copy source is the server's
  `proxy.copy_source` (last finished sibling with entries); `previous_child` is
  named even when there is nothing to copy. Copying calls
  `POST /template-copy` and refreshes the diary; a failed copy keeps the choice
  on the page.
- The stage machine sets `diaryMounted = false` when the active subject changes
  and waits for the page's choice before `onEnterDiary({ reset: true })`. Without
  that, the next child's name sat above the previous child's read-only entries.
- A copy marks the next diary **seeded** (`seededFromCopy`: `onEnterDiary({
  reset, seeded })` -> `actions.load`) until the first write. While seeded the
  notice above the timeline asks for adaptation and the top bar does not switch
  to the submit call to action; the review modal additionally requires the
  "I have gone through the entries ..." acknowledgement before submitting. Both
  are client-side only (no provenance, decision 18).
- In a proxy study the review title names the child (`reviewSubjectName` from
  `participant_display_name`); self-report studies keep the generic title.
- Copying is a study setting (`allow_template_copy`, default on). The page text
  is `study_text_proxy_handoff` (placeholders `{previous_child}`,
  `{next_child}`) with localized `diary.proxyHandoff.*` defaults.
- The e2e fixture is `newui_18_proxy` (`backend/studies_config_new.json`): one
  day, closed, so its family comes from a roster upload - the same path a real
  proxy study takes. `tests/e2e/proxy-study.spec.js` uploads that roster (one
  parent, two children) through the admin endpoint, then drives the whole flow:
  fill in and submit the first child, copy its entries for the second, adapt one
  entry and submit that diary too.
- Tests: `tests/unit/proxy-handoff.test.js` and
  `tests/unit/welcome-children.test.js` for the conditions,
  `tests/components/proxyhandoff.spec.js` for the page states,
  `tests/components/stagehandoff.spec.js` for the "do not mount the next diary
  before the choice" ordering (and the `seeded` flag), plus
  `tests/components/welcome.spec.js`, `tests/components/diarynotice.spec.js` and
  `tests/components/reviewmodal.spec.js` for the proxy wording and the
  acknowledgement.

## Toast placement
- Above 1200px the toast keeps the panel's width and stays tied to the panel it
  reports on (D28), but it sits one gap *left* of the panel's column instead of in
  it. Inside the column it covered the footer, and the only part that takes a
  click is the Undo button - so reaching "Speichern und weitere" through the toast
  could undo the entry just saved. Below 1200px the panel is a dialog in the top
  layer, so the toast cannot cover it - while the panel is open the toast is
  painted underneath it, which is why a delete closes the panel
  (`deleteWithUndo`).
- **A receipt never takes the pointer, at any width** (`components.css`:
  `pointer-events: none` on the region's children, `auto` only on
  `.t-toast__action` / `.t-toast__close`). This is the same rule as the placement
  above, one layer down: the phone band sits exactly where the participant taps
  next (a timeline entry, a day heading), and when the box took clicks a tap there
  reached the toast - or its Undo, which reverses the action the toast confirms.
  A toast that covers something must never also own the click.
- The toast is dismissible before its 6 s run out. The close control is icon-only
  on purpose: a text label ("Schließen" / "Dismiss") took width from the message
  and wrapped it onto a third line. `ui/toast.js` always appends it; an
  action-less toast (an error line) is dismissible too.
- `ui/activityPanelForm.js` hides the toast when the *next* entry's form opens
  (`show()`): the receipt belongs to the entry just saved, and on desktop it would
  otherwise still be on screen while the next save is configured.
- `activity-lifecycle.spec.js` ("the save toast does not swallow the next save")
  clicks the next save with a 3 s timeout, so a regression cannot hide behind
  the toast timing out.

## Day names
- Study day labels arrive per language (`days[].display_names`) and every screen
  renders them through `dayLabel()` in `domain/diary.js` - the rail, the day nav,
  the timeline headings, the day select, the "also on other days" chips and the
  boundary hint. Never slice the internal `name`: it is English, so
  `name.slice(0, 2)` gave every participant "mo", "tu", "we" whatever language
  the study ships.

## Accessibility & mobile
- Participants answer on phones and include older adults, so both are treated as
  first-class: `frontend/tests/e2e/a11y.spec.js` runs axe-core (WCAG 2.0/2.1/2.2
  A + AA) over the app and its views, and `touch-targets.spec.js` checks the
  phone layout (no sideways scrolling, >= 24x24 primary controls).
- Never put `aria-label` on an element without a role. Dialogs use a real
  `<dialog>`; `ui/panelHost.js` is the one place that decides between the
  desktop column and the modal dialog.
- Full-screen modals size to the visible viewport (`100dvh` in
  `components.css`), never the large one: `100vh` extends behind mobile browser
  toolbars and puts the footer's save button under the back/menu controls. The
  phone activity dialog is also a flex column (`.t-modal`), so its head and
  footer stay pinned and only the body scrolls -
  `tests/components/activitydialog.spec.js` pins both halves.
- Do not disable zoom in the viewport meta (`user-scalable=no`,
  `maximum-scale=1.0`).
- Interactive targets need 24x24 CSS px (WCAG 2.2 SC 2.5.8). Inline links in a
  wrapping row need padding, and a row of links must offer a break opportunity.
- Components are mounted on their own fixture pages under
  `frontend/tests/components/` (D33 rule 8), so a broken view fails in seconds
  without the stack.

## Drawer menu
- `#menu` (`ui/drawer.js`) groups entries into **Help**, **Tools**, **Settings**
  and a final **Legal** section for the deployment's imprint and data
  protection (the study's own `footer_links` stay under Help). Each
  `.t-drawer__group` carries its own small uppercase heading and, after the
  first group, an `<hr>`. A group whose `li` entries are all hidden is hidden
  too (`drawer.syncSections()`, called at the end of `shellChrome.apply`), so no
  heading or rule is left dangling for the current study or stage.

## Localization
- Locale resources are in `frontend/src/locales/` and ship inside the app.
- Language fallback order: URL `lang` -> browser language -> study default.
- `frontend/tests/unit/page_i18n_keys.test.js` enforces that every key the app
  requests exists in every locale file. Add keys to all three locales in the
  same change.
- Markup hooks (`data-i18n`, `data-i18n-aria-label`, ...) and `t('key')` are
  resolved by `data/i18n.js`; the locale URL comes from `config.localesUrl`.

## Study texts
- Consent, instructions, tasks and thank-you texts come from the server in the
  `study-config` payload (`study_text_*`), already resolved to the selected
  language. Views render them as Markdown through `domain/markdown.js`; do not
  add a second copy of the text to the locale files.
- The instructions stay readable while the diary is the stage: the drawer's
  "Anleitung" / "Instructions" entry opens `ui/instructionsDialog.js`, a
  read-only modal over the diary. It does not mark anything completed and does
  not change the stage, and it renders the study Markdown with
  `headingOffset: 2` because the dialog title is the `h2`. `domain/instructions.js`
  decides when the entry exists (diary stage plus non-empty text), so a study
  without instructions text gets no entry. Opening it reports the unlinked
  `instructions.opened` UX signal (`source: menu`), like the help dialog's
  `help.opened`.

## App help
- The app's own walk-through is **How to use the diary** (`ui/helpDialog.js`),
  separate from the study's instructions: nothing in it comes from the study, so
  the text lives in the locale files (`diary.help.*`) in all three languages.
- It is offered whenever the diary exists (`domain/help.js`: stage `diary`,
  which includes the read-only view after submission), from the drawer and - on
  desktop only - from a question-mark button beside the menu. Phones keep the
  drawer entry; the topbar already holds menu, title and Review. Each open
  reports `help.opened` (`source: menu|topbar`) as an unlinked UX signal.
- Four short steps (add, change/remove, check the days, review and submit) and
  one annotated screenshot. Wording stays study-agnostic: it says studies
  *usually* set a minimum per day, never a number. Step 3 names where copying
  lives ("Copy this day" in a day heading, or "Copy days…" in the menu).
- **Parallel activities are a second line of step 1**, not a fifth step, so the
  four markers in the picture keep matching the list (`steps.addParallel`). The
  sentence names the three routes - "At the same time…" in an entry, the
  `+ Parallel` chip on a desktop block, and a new entry with overlapping times -
  and states the study's permission as a condition ("if the study allows it"),
  because that sentence does not read the payload and stays valid for every
  study.
- **The skip sentence is study-aware.** `domain/help.js#helpSkipTextKey` returns
  the locale key for step 4 only when `canSkipDiary` is true, choosing
  `submitSkipReview` when `showSkipInReview` is true and `submitSkipMenu` when
  the review route is switched off; `helpEntry.js` passes the session through
  `getSession` so a study without skipping never advertises the option.
- The footer note says entries are saved automatically and names the invitation
  link as the way back. `diary.help.browser` recommends opening the invitation
  link in the phone's browser (Chrome/Safari) instead of an in-app browser when
  something does not work, and reassures that saved entries are kept. A second
  note (`diary.help.contact`) appears only when
  `hasContact(session)` is true, pointing at the Contact entry in the menu
  without opening an empty dialog or advertising a contact that does not exist.
- **FAQ and search.** Below the steps the dialog shows a small study-agnostic
  FAQ (`diary.help.faq.items.*`; topic order in `domain/helpFaq.js`): time
  entry and the typed fallback, refused saves, the next-day/midnight rule,
  parallel activities (as a study-permitting condition, with the overlap limit),
  desktop selection, desktop edge dragging (opt-in, naming the checkbox and the
  pointer-only gesture), copying days, continuing later, reviewing/submitting,
  skipping, and contact. A search box at the top (`ui/helpFaq.js`,
  `domain/helpSearch.js`) runs entirely client-side over the four steps and the
  FAQ in the current interface language, folding accents/`ß` like the catalogue
  search and ranking title above keywords above body. While a query is present
  the matching answers replace the default content; Escape clears the query
  first and closes the dialog only on the next press. Search works whether or
  not signal collection is on; when `save_ux_events` and consent allow it,
  `help.searched` is reported once per settled term with the folded, capped
  `query` and a boolean `matched`; which help entry matched is not recorded.
  Study instructions are not indexed yet - the search covers the app's own help.
- The picture follows the layout (`<picture>` at the 1200px breakpoint) and ships
  per language, because the interface in it is translated too:
  `src/assets/help/diary-{desktop,mobile}-{en,de,sv}.webp`. They are generated,
  not hand-made: `cd frontend && npm run help:screenshots` seeds a demo diary on
  the running dev stack, draws the numbered markers the steps refer to, and
  writes the six files (`tools/help-screenshots.mjs`). Re-run it when the diary
  layout changes; a help picture that shows yesterday's buttons is worse than
  none.

## Entry page
- Opening `frontend/` without a study in the URL is not a failure: `ui/boot.js` asks `GET /api/listed_public_studies?lang=<lang>` and `ui/views/studyList.js` renders one link per study (`ui/stageMachine.js` hides the diary chrome for it, like the other non-diary pages). The server decides what may appear - studies with `is_listed_publicly: true` that are also open, running and not paused - so the list never offers a study the diary would refuse.
- The entry page creates no identity: each link carries only `study` (plus the current `lang`). The participant id is generated by `ui/identity.js` when the link is followed, which is why opening the page cannot add a participant.
- `study` names the study; the legacy pre-v1 spelling `study_name` is accepted as an alias, with `study` winning when both are present. A study name in the URL that cannot be joined (unknown name) falls back to the same entry page, with the notice `diary.entry.requestedStudyNotFound` at the top above the page title. The name is only used to explain the miss; it never creates an identity.
- An empty list falls back to the `diary.stage.noInvitation*` page, and a failed request to the usual failure page with *Try again*. Guards: `tests/e2e/entry-page.spec.js`, `tests/e2e/failure-page.spec.js`, `tests/e2e/a11y.spec.js`.

## Banner messages
- `data/messages.js` fetches `GET /api/messages` (server message + the study's
  own one) and returns `{text, key}` or nulls. Failure is silent by design: a
  missing banner is not a reason to interrupt a diary.
- `ui/messageBanner.js` renders them above the top bar inside `#app`, in normal
  flow, so **no sticky offset has to know about the banner** - it scrolls away
  with the page. Text is plain text with `white-space: pre-line`; the close
  button only removes the element.
- `ui/dismissedMessages.js` and `ui/devicePreferences.js` are the allow-listed
  `localStorage` modules (`DEVICE_STORAGE_ALLOWLIST` in
  `tools/check-architecture.mjs`, asserted by `architecture.test.js`). The first
  stores opaque message keys only; the second stores small boolean UI
  preferences (currently the typed-time-entry toggle). Neither stores a pid,
  study name or diary text. The dismissal key covers the text and `revision`, so
  an edit or a fresh activation re-shows the banner to someone who dismissed the
  previous version. Broken/blocked storage means "defaults", never an exception.
- Wiring: `main.js` creates the controller and `ui/startup.js` triggers the first
  load through the language switch (`onLanguageChanged`), so the server resolves
  the text in the language that is actually on screen. `main.js` is at its size
  cap - that is why the load sequence lives in `startup.js`.

## The study's time grid
- `study.time_step_minutes` (allowed: 5, 10, 15, 20, 30, 60 - multiples of five
  that divide 1440, so midnight stays on the grid) is how precisely a time can be
  typed. 5 is what makes the quarter hours a native picker offers survive; 10 is
  the historical grid.
- `study.min_duration_minutes` (multiple of the step) is the shortest entry. It
  is what keeps a block large enough to see and tap when the step is fine. With
  step 5 / minimum 10 the smallest block is today's 10-minute block.
- One module resolves both: `domain/timing.js#timingFor(diary)`. Nothing else
  may import `STEP_MINUTES` for a decision - it is only the fallback default.
- **A stored row is never invalidated by a settings change**: `timeRange` keeps
  an edit's times exactly as stored until the participant changes one, and
  `validateActivity` receives `timesUnchanged` so the grid and minimum checks are
  skipped for an unchanged range (e.g. a 10-minute entry after a study moved to
  a 15-minute grid). Without that, raising a setting would lock old data.
- The error texts are step-aware (`diary.error.notOnStepGrid`, {% raw %}`{{step}}`{% endraw %}) and
  the nudge shortcut moves one study step (`diary.shortcuts.nudgeStep`).

