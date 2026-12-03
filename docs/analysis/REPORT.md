# Does the workflow actually get quieter? — gdp review-history analysis

**Date:** 2026-06-09 (revised same day after reviewer critique); refreshed **2026-07-11** to the July snapshot; **2026-07-15** the covered-class falsifier was run (Phase 112); refreshed **2026-11-20** to the November dataset — see § Revision notes.
**Filed as:** colleague-review item 4 (Medium, in the maintainer-side `REVIEW_CHECKLIST.md` — not in the public tree)
**Source:** `~/Projects/gdp-query-system` — `review_tasks.md` + `review_tasks_archive.md` (80 rounds, 5,164 findings, 2026-02-23 → 2026-11-17) + convention history (`CLAUDE.md`, and from 2026-10-31 `.claude/convention_map.project.md` § Rule catalog; 88 conventions, all dated).
**Reproduce:** `python3 mine_gdp_reviews.py` (read-only against the gdp clone) → `gdp_review_metrics.json`.

## Verdict

The thesis survives, but only in its severity-weighted form, and the headline
must rest on denominator-free shares — not on endpoint-to-endpoint rates.

- **Do NOT claim** "findings per round go down." They go up — Q1 averaged 34.9
  findings/round, Q4 averaged 158.4 (quarters of the 80 rounds in round order). Two reasons, both structural: the rubric
  grows (every promoted convention adds something to check), and late rounds
  file one task per call site where early rounds bundled.
- **Do NOT claim** "roughly ten-fold." That figure was criticals-per-100-commits
  computed endpoint-to-endpoint, and the endpoint months are the two least
  representative: February is the repo bootstrap (initial commit 2026-02-06), and
  the latest month is always partial — November, as of this snapshot, is four
  review rounds to 2026-11-17, the last (Round 84) still being worked.
- **DO claim** the early severity-share fall, which needs no activity
  denominator: the critical share of findings fell from **21.4% (Feb) to 5.4%
  (Apr)** — the last full month before Round 70's retro-application sweep. The
  low-severity share rose from **22% (Feb) to 59% (Apr)**, and the
  activity-normalized rate corroborates it: criticals per 10k effective lines
  changed fell **~3.2× from the March peak (9.7) to May (3.1)**.
- **Do NOT claim** what the share did after that. From May it moves with the
  review instrument more than with the rules: **16.7% in May** (the Round 70
  sweep, promoted rules re-filed per call site), 0.0% in June and 4.8% in July,
  **13.1% in August** (Round 76, the first full round under a newer model
  generation with a repository-derived scope, plus Round 78's second-vendor
  survivors), 2.8% in September (after a refute-by-default severity check; the
  same vendor's own arms filed 11.3%), and 1.7% and 2.3% in October and partial
  November, under a newer model generation again (§ The August rise, and after).
  August is not excused the way May is: much of its backlog was real, so June
  and July's quiet was partly unseen.

## Monthly series (from `gdp_review_metrics.json` § monthly)

| Month | Rounds | Commits | Eff. lines | Med. lines/commit | Findings | 🔴 | Crit/100c | Crit/10kL | Crit share | Low share |
|---|---|---|---|---|---|---|---|---|---|---|
| 2026-02 ¹ | 7 | 390 | 82,125 | 65 | 285 | 61 | 15.6 | 7.4 | 21.4% | 22% |
| 2026-03 | 47 | 1,534 | 166,335 | 21 | 1,546 | 162 | 10.6 | 9.7 | 10.5% | 29% |
| 2026-04 | 12 | 913 | 119,216 | 22 | 1,090 | 59 | 6.5 | 4.9 | 5.4% | 59% |
| 2026-05 | 2 | 479 | 146,290 | 13 | 270 | 45 | 9.4 | 3.1 | 16.7% | 43% |
| 2026-06 | 2 | 373 | 286,111 | 16 | 68 | 0 | 0.0 | 0.0 | 0.0% | 75% |
| 2026-07 | 2 | 276 | 193,223 | 154 | 62 | 3 | 1.1 | 0.2 | 4.8% | 55% |
| 2026-08 | 2 | 186 | 408,884 | 273 | 510 | 67 | 36.0 | 1.6 | 13.1% | 29% |
| 2026-09 ³ | 1 | 388 | 516,352 | 163 | 254 | 7 | 1.8 | 0.1 | 2.8% | 48% |
| 2026-10 | 1 | 210 | 307,988 | 145 | 459 | 8 | 3.8 | 0.3 | 1.7% | 51% |
| 2026-11 ² | 4 | 82 | 186,038 | 955 | 620 | 14 | 17.1 | 0.8 | 2.3% | 60% |

¹ Bootstrap month — repo's initial commit is 2026-02-06; activity denominators unreliable.
² Partial month — November to 2026-11-17, four rounds, the last (Round 84) still being worked. Don't anchor claims on it. (June's single June-8 critical from an older snapshot was reclassified out during a later consolidation, so June's critical share is 0.0%.)

³ After a refute-by-default check of every high-severity finding; as filed, its four review arms read 13.7% (43 of 315), and the same vendor's own two arms 11.3% (26 of 231). From October the reviewer is a newer model generation (§ The August rise, and after).

From July the per-commit columns do not compare with earlier months: commit size grew roughly tenfold as the project moved to one squash-merged commit per pull request (Confound 1). Read the shares, with the per-line rate as the check.

"Eff. lines" excludes vendored/generated paths (`**/node_modules/**`,
`google-cloud-sdk`, lockfiles, data/log dirs); without the exclusions February
alone carries ~435k lines of vendored Playwright/`@types` churn.

## The May outlier, explained

All 45 May criticals come from Round 70 (2026-05-12), the first review after a
2.5-week gap. Reading the 45 titles: **roughly 25 are enforcement of
already-promoted conventions at additional call sites** — ~10 security-rejection
logging adds, 6 `redirect: 'error'` adds, ~7 input-bounding caps — filed one
task per site. A handful are genuine novel defects (a wrong import path that
breaks runtime, JWT shape validation before SDK calls). So the bump is mostly
the map being applied ever more broadly, not a regression to February's defect
rate.

A **review-process change underlies the granularity.** On 2026-04-17,
`TECH-LSP-REVIEW` (`2f3c5497`) made `/codebase-review` language-server-aware: it
added a `pyright`/`tsc` diagnostic stage and — load-bearing here — routed the
Step 9 convention **sweeps through `LSP.findReferences`**, which amplify a single
promoted convention into one task per call site across the whole tree (where
grep had only approximated). The same-day `TECH-SEMGREP-CHECKS` (`b9984ac7`) and
the 2026-04-20 `53764e3f` — which retired the noisy `audit-trail-gaps` /
`state-mutation-logging` greps into the `/security-audit` LLM agents — round out
the shift from a pure-grep pre-scan to grep + LSP + Semgrep. Round 70
(2026-05-12) was the first *broad* sweep to exploit the LSP amplification, which
is why criticals jumped while the incremental (changed-files-only) Round 69
(2026-04-25) had stayed at 10. The instrument got sharper; the code did not get
worse.

That classification is a manual read of 45 titles, not automated. Note
the May per-line rate (3.1) does *not* bump — the per-commit bump (9.4) is
partly the shrinking-commit artifact.

## The August rise, and after

August's 67 criticals come from two rounds. **Round 76 (2026-08-02), 50 of 400
(12.5%)**, was the first full round under a newer model generation, with a scan
scope derived from the repository rather than from the convention map; its
archive section holds a code-quality leg, a security leg appended under the same
header, and 16 carry-over tasks re-filed when the round closed. **Round 78
(2026-08-05), 17 of 110 (15.5%)**, ingests the survivors of a two-vendor
comparison (82 rows, 13 critical: a second vendor's (Codex) independent runs on
the identical tree, adjudicated against Round 76, with only its unmatched
findings filed) and the round's close-review residue (28 rows, 4 critical).

Unlike May, these are mostly not already-promoted rules re-filed per call site,
and they are not all independent discoveries either. Read by title, most are
real defects: invalid SQL that meant a feature had never worked, migrations
indexing a view no migration creates, an eval gate that passed when its
fixtures errored, tests whose skips hid what they asserted. But Round 76 also
promoted two conventions the same day (report-and-exit integrity, and a test
must not mock, skip or re-implement what it asserts) and filed their instances
one per site, and some of its criticals are such instances or rows asking for a
missing test. Bucketed by the first path each cites, **30 of Round 76's 50
criticals sit in tests, data scripts, migrations or CI** (`tests/`, `e2e/`,
`scripts/`, the data pipelines' scripts, the database sync tool, `migrations/`,
`.github/`) rather than the application code (`agent/`, `frontend/`), against
16 in the application code and 4 with no path; three of the 30 were raised to
critical by Round 78's cross-vendor adjudication. Across Rounds 70–75, 46 of 48
criticals had cited the application code. That is the scope change showing.

So August is not excused the way May is: much of it was real backlog, and the
quiet June and July bounded what that era's reviewer looked at, not what was
there.

What came after does not separate the rules from the reviewer. By the same
vendor, as filed: Round 76 (August) 12.5%, Claude's two arms of Round 79
(September) 26 of 231 (11.3%), Round 80 (October) 8 of 459 (1.7%) and Round 84
(November) 12 of 502 (2.4%). The drop comes between 20 September and 19 October,
and so does a change of reviewing model: Round 79's header names the earlier
generation for its September run, and from October every one of the project's
commits is co-authored by the next one (a commit trailer names the committing
session, not each review worker). The
rounds differ in other ways too (test-file coverage, and open tasks
deduplicated away before filing), so the later months are reported here, not
claimed. September's archived 2.8% is lower still because Round 79 unions both
vendors' scans and put every high-severity finding through a refute-by-default
verifier, after which 7 criticals remained. Rounds 81–83, in November, were run
by the second vendor.

The title read is manual; the path buckets are a command over the archive.

## Confounds — checked, with directions

1. **Commit size changed twice (per-commit rates do not compare across the
   period).** Median lines/commit fell 65 → 13 from February to May as the
   workflow moved to parallel batches and smaller automated commits, inflating
   the per-100-commits denominator; then it grew roughly tenfold from July (154
   in July, 145–273 through October; November's 955 is a partial month) as
   squash-merged pull requests — one commit each — rose from about 70% of
   commits in July to 99% in September. Handled by (a) anchoring the headline
   on denominator-free shares and (b) the per-10k-effective-lines rate, which
   is robust to commit granularity and still falls ~3.2× Mar → May.
2. **Per-site task granularity (biases against).** Late rounds file one task
   per call site; early rounds bundled. From Round 70 on this is driven by the
   `LSP.findReferences` amplification added 2026-04-17 (`TECH-LSP-REVIEW`),
   which locates every call site precisely rather than approximating with grep.
   Inflates late-period finding and critical counts.
3. **Severity labels are the reviewer's own (direction not fully pinned).**
   The rubric is impact-categorical and predates this analysis — 🔴 = "data
   integrity risk, security vulnerability, production crash potential"
   (gdp `codebase-review/SKILL.md:304`, `WORKFLOW.md:542`) — and nothing in it
   references the convention map or novelty. The one directly testable case
   runs against the "known → labeled lower" drift hypothesis: Round 70's
   map-enforcement findings were labeled 🔴, not discounted. But one round is
   not proof; treat the shares as primary evidence and the rates as the check.
4. **Endpoint months are unrepresentative (cuts both ways).** February is
   bootstrap; November is partial. All rate claims anchor on interior full
   months, with Feb/Nov shown but flagged.
5. **The reviewer changed, and after July it dominates.** A wider scope and
   rules promoted the same day in August, a two-vendor union with a
   refute-by-default severity check in September, and a newer model generation
   from October each moved the critical share more than any month of new
   conventions. This is why the claim stops at the early fall.

## The process-induced-findings sentence (for any public claim)

Many findings are process-induced: the rubric itself generates per-site
enforcement tasks as conventions broaden, so total findings track the rubric's
size, not the code's health. The loop's job is driving the *severe* rate down —
and that is the rate that fell early, in share and per line changed. Per-commit
rates do not compare across July's change in commit size (Confound 1), and after
July the share tracks the reviewer (Confound 5).

## Convention accretion

88 conventions as of 2026-11-17, every one dated by first appearance in git
history (2026-03-04 → 2026-10-31): 78 by 2026-05-14, unchanged through the July
snapshot, then a 79th on 2026-07-13 and ten in all by 2026-10-31. On 2026-10-31
gdp moved its conventions out of `CLAUDE.md` § Prevention Conventions into a
rule catalog (`.claude/convention_map.project.md`). The catalog holds 96
entries, including 8 former testing patterns, so the count keeps the old
meaning: the 87 former Prevention Conventions bullets plus the one rule added
since. The dataset's `rule_catalog_count` is the whole catalog.

July snapshot, as written then:
78 conventions in gdp's CLAUDE.md § Prevention Conventions as of 2026-07-11
(unchanged from the June snapshot — Rounds 73 and 74 promoted none, confirming
the plateau); every one dated by first appearance in git history
(2026-02 → 2026-05-14).
Stale figures (1,400+ findings / 67 conventions) updated in README.md,
CLAUDE.md, WORKFLOW.md, and the monograph; the two "rounds 1–67" references in
CLAUDE.md § Provenance and the maintainer-side HANDOVER.md (never in the public
tree; deleted as spent by Phase 194) correctly describe the 2026-04-30 extraction event and were left as-is.

## Revision notes (2026-06-09, second pass)

Reviewer critique of the first version surfaced four issues, all confirmed:
the ten-fold claim rested on the two least representative endpoint months; the
commit-granularity confound is real (median 65 → 11) and biases toward the
per-commit trend, falsifying the earlier "all confounds bias against" sentence;
the severity-label confound's direction was asserted without grounding; and
stale headline figures remained in README/CLAUDE/WORKFLOW. Fig. 7's bars were
re-based from criticals-per-100-commits to the denominator-free critical share,
June was relabeled partial, and the miner now emits `effective_lines_changed`,
`median_lines_per_commit`, and `critical_per_10k_lines` per month.

## Revision notes (2026-07-11, July snapshot refresh)

Re-mined after gdp's final pre-launch review rounds landed. Round 73 (2026-06-30,
Code Quality, 45 findings, 0 critical) and Round 74 (2026-07-10, 37 findings, 2
critical — a Code Quality pass with the OWASP security-audit tasks appended under
the same section header, so the miner types the round `quality`) bring the corpus
to **71 rounds / 3,298 findings / 78 conventions**. June flipped from a one-round
partial to a complete two-round month (its lone June-8 critical was reclassified
out of the archive during a later consolidation, so June critical share is now
0.0%), and July becomes the new partial endpoint.

The headline **holds in its severity-weighted form and gets stronger, not by
falling further but by staying down**: critical share fell 21.4% → 5.4% (Feb →
Apr), then, the Round 70 sweep aside, held in the low single digits through
partial July (May 16.7% during the sweep, June 0.0%, July 5.4%) while the
rubric kept growing. It is no
longer a monotonic decline — July ticks up from June's zero — so the prose was
reworded from "severity falls" to "**fell sharply, then held low**." No new
conventions promoted (plateau confirmed). Fig. 7 was hand-redrawn to six points
(June de-partialed, July added as the partial). Number sites updated together:
`gdp_review_metrics.json`, this report, `docs/workflow.html`, `README.md`,
`CLAUDE.md`.

## Revision notes (2026-07-12, limitations pass + the covered-class test)

An external critique of the public § II / Fig. 7 framing made four points, all
accepted: (1) the **maturation confound** — critical rates fall in most young
codebases as the foundational mistakes get fixed, so the 21% → 5% decline is
consistent with ordinary maturation and nothing published separated the two
hypotheses; (2) **n=1 with the loop's author as reviewer and severity grader** —
and the June reclassification shows the labels move in consolidations (counted,
June is ~1.5%, not 0%); (3) **small-n volatility in the tail** (68 findings in
June, 37 in July — one round moves the share by double digits); (4) the public
copy carried **none of the caveats this report already recorded**. The landing
page § II and the monograph's "Does it actually get quieter?" section now carry
an explicit limitations block and a falsifier statement, and the claim is
weakened to correlation-plus-mechanism: the severe share fell early and stayed
low while the rubric grew, and where a convention is mechanized its machine
check makes silent recurrence of that finding class structurally harder (a
prose-only convention's gate is the reviewer re-armed with the map).

### The covered-class test (run — Phase 112, 2026-07-15)

*Scope: the July 2026 archive (3,298 findings under that snapshot's counting
rule). Not re-run on the November dataset: its script reads the convention
layout gdp retired on 2026-10-31.*

The analysis that would separate the loop from maturation: partition every
finding into **(A)** classes covered by an already-promoted convention at the
time of its round versus **(B)** classes nothing covered, and track both per
100 lines of diff per round. Maturation depresses A and B together; enforcement
selectively suppresses A. Three amendments were applied, all grounded in this
report's own earlier findings:

1. **Separate new-code recurrence from retro-application backfill.**
   Post-promotion sweeps file covered-class findings *by design* (Round 70:
   ~25 of its 45 criticals were one-per-call-site enforcement of existing
   rules, not new defects). A naive A-series would *rise* after promotion in
   sweep months and falsely falsify the claim.
2. **Split by enforcement tier.** Mechanized conventions (checks.yml /
   semgrep / hooks) are blocked before the review ever runs, so their archive
   recurrence is ~zero by construction; the informative subset is the
   prose-only conventions.
3. **Prefer the event-study form.** Promotion selects on recurrence bursts
   (the cross-round survival gate), so regression to the mean guarantees some
   post-promotion decline in A even with zero enforcement. Primary metric:
   recurrence of the *specific* promoted pattern in new code after its
   promotion date; the A/B time series is the secondary view.

**Method.** All 3,298 findings were classified against the 79 dated conventions
in the map at the 2026-07-15 run date (the § accretion figure of 78 is the
2026-07-11 snapshot; the map gained one entry between the two dates — a
convention name first appears in git history 2026-07-13) with a transparent
signature classifier (distinctive helper/option identifiers
— `_sanitize_log`, `encodeURIComponent`, `follow_redirects`, `max_output_tokens`,
`redirect: 'error'`, … — that recur verbatim in findings, plus a documented
prose-keyword layer). Each convention's *promotion* date (first CLAUDE.md git
appearance) and its *mechanization* date (first appearance of a real machine
gate for it: semgrep rule / `checks.yml` check / eslint error rule) were dated
independently. The classifier was validated blind by an independent labeler on a
100-finding stratified sample: **precision 0.80, recall 0.66, exact-class
agreement 0.82**. Low recall is conservative for the A/B contrast (missed
covered findings fall into B, diluting the difference). Reproduce via
`covered_class_analysis.py` (a dev-repo research artifact — it hardcodes gdp
convention signatures, so it is excluded from the public mirror; re-running it
needs the private archive).

**Result — the rate test is inconclusive; one denominator-free signal
survives.** gdp's review instrument changed twice mid-history — the grep check
registry (2026-03-20) and semgrep + LSP (2026-04-17, the activation "spike") —
which surfaced a whole-tree backlog across *every* finding class, covered and
novel alike, then collapsed as the tree was swept clean. The truly-novel
(uncovered) baseline itself swings **161 → 169 → 445 → 13 per 100k eff-lines**
across the four instrument eras, so per-window recurrence *rates* are dominated
by the instrument, not by code health or enforcement — for A and B classes
alike. Rate-normalized, the test does not separate the loop from maturation.
The one signal robust to this is within-convention and denominator-free:
**14 of 26 mechanized conventions have zero post-gate new-code recurrence
(21 of 26 have ≤ 2)** — for 13 of those 14 the class had been recurring in the
review before the gate landed (1–14 prior findings) and then stops; the
fourteenth (an abort-cleanup rule) appeared only in the activation sweep, so it
is not evidence of a reduced recurrence. Prose-only and novel classes keep
recurring into the late period. **The signal is not uniform, and the exceptions
cut against it:** the five mechanized classes that keep recurring post-gate
include the *two highest-volume* ones — Logging (~13 post-gate) and Engine
selection (~15) — where the machine gate is narrower than the prose convention
or the class is broad enough that the rule catches only part of it. So "the gate
kills the class" holds for the many small, sharply-scoped classes and fails for
the few big fuzzy ones. **Two load-bearing caveats:** (1) it is partly true
*by construction* — the machine gate catches the class before the review runs,
so it stops appearing as a review finding whether or not fewer are written; it
proves the gate works, not that the codebase is healthier absent the gate.
(2) the classifier's 0.66 recall runs *against* this count, not with it — a
missed post-gate finding makes a class look collapsed when it isn't, so "14 of
26 to zero" is an over-count to the extent recall < 1 (the two heaviest classes
not collapsing is consistent with real post-gate recurrence the classifier
under-counts elsewhere). For **prose-only conventions**, covered-class
recurrence tracks the maturation baseline — **no separable enforcement effect is
detectable** (see below).

**Prose-only conventions (the informative subset per amendment 2).** Rate per
100k eff-lines across the four instrument eras, covered-prose beside the novel
baseline in the same windows: **covered-prose 24 → 45 → 48 → 3**, **novel
161 → 169 → 445 → 13**. Both rise through the grep and LSP activations and crash
in the late period; the novel baseline spikes 2.6× at the 2026-04-17 activation
while covered-prose barely moves, and the covered-prose *share* of novel bounces
(0.15 / 0.26 / 0.11 / 0.23) with no trend. The trajectories are
instrument-dominated and covered-prose never falls *relative* to novel — so the
prose convention's independent contribution cannot be isolated from
maturation-plus-instrument. *No separable effect detectable*, not a clean null.

**Verdict.** The covered-class test **confirms the mechanization-specific
clause** already in the § II / monograph copy ("where a convention is mechanized
its machine check makes silent recurrence of that finding class structurally
harder") — for the sharply-scoped mechanized classes, with the two heaviest as
disclosed exceptions — finds **no separable effect for the prose-only clause
(inconclusive, not a proven null)**, and confirms **maturation is entangled and
large**. It does *not* support a blanket "the loop suppresses
covered classes beyond maturation" claim. So the Phase-98 weakened *claim*
stands unchanged, and this decision (2026-07-15, Phase 112) is: keep the
correlation-plus-mechanism framing and record the falsifier as *run, with a
mixed result* — more credible than the aggregate chart alone, because the test
was run and the mixed result reported rather than buried. The landing page
(`docs/index.html`) and monograph (`docs/workflow.html`) said the test "has not
been run"; that stale status was corrected to "run, mixed result" (a factual
correction — the claim itself is unchanged). Promoting the mechanization finding
to lead § II evidence was considered and declined (the by-construction caveat +
n=1 + classifier error bars make it too thin to headline).

### Points already covered, and one honest "say so"

- **Diff-size denominator:** already emitted (`effective_lines_changed`,
  `critical_per_10k_lines`) and already this report's corroborating check.
- **Finding-counting policy:** the process-induced-findings section above is
  the policy statement; per-call-site filing became precise and tree-wide with
  the LSP-driven review (2026-04-17) and is why raw counts track rubric size,
  not code health.
- **Demotion ledger:** the demotion pipeline exists (static staleness sweep +
  the FP fire ledger), and zero retirements have been adjudicated to date. A
  rule set that has retired nothing yet is a young audit — that is the honest
  description, and it is disclosable as such.
- **Second-codebase replication:** the other codebase running the loop is the
  same author's, far smaller, and in a different domain. Its month-one
  critical share is not an independent control, and no such comparison is
  published.

## Revision notes (2026-07-15, covered-class falsifier run — Phase 112)

The covered-class test above was **run** (it had been specified-not-run since
2026-07-12). Full method and result are in § "The covered-class test"; the
one-line outcome: the rate-normalized test is **inconclusive** (the twice-
changed review instrument confounds per-window rates for covered and novel
classes alike — the novel baseline itself swings 161 → 169 → 445 → 13 per 100k),
and the one robust, denominator-free signal — mechanized conventions' classes
stop appearing after their gate (14 of 26 to zero) — **confirms the
mechanization clause but is partly true by construction**, while prose-only
conventions show **no separable effect from maturation** (inconclusive, not a
clean null). Decision: the Phase-98 weakened *claim* stands unchanged; the
falsifier is now recorded as run with a mixed result, not promoted to lead
evidence. The landing page and monograph had their stale "not run" status
corrected to "run, mixed result" (a factual correction flagged by the phase's
fresh-eyes review — the claim itself is unchanged). Reproducible via the dev-repo
`covered_class_analysis.py` (mirror-excluded; it hardcodes gdp convention
signatures).

## Revision notes (2026-11-20, November refresh)

Re-mined to 2026-11-17: 80 rounds, 5,164 findings, 88 conventions. Two things
changed besides the window. **What counts as a finding:** every filed task row,
whatever its status, under the round heading it sits beneath. The July miner
skipped in-progress rows and credited a few rows under other headings to the
round before them, which moves three July-era figures: March 1,549 → 1,546
(163 → 162 critical), April 1,089 → 1,090, and Round 74 37/2 → 36/1 (the
revision notes above keep the old figures as written). **The convention
source:** see § Convention accretion.

The headline was narrowed from "fell sharply, then held low" to the early fall
alone. After July the share follows the reviewer: a wider scope and new rules in
August, a stricter severity check in September, a newer model generation from
October (§ The August rise, and after). So the later months are reported, not
claimed, and the July framing, which leaned on a quiet June and July, overstated
what those months showed. The covered-class test was not
re-run, so § The covered-class test stays the July 2026 study. Number sites
updated together: `gdp_review_metrics.json`, this report, `docs/index.html`
(§ II, its chart and data table), `docs/workflow.html` (§ IV and Fig. 7),
`README.md` and `docs/one-rule.md`.
