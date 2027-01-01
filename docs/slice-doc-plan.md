# Slice documentation plan

Which documentation surfaces a shipped slice brings up to date, and the rules for each. This is the
doc `.aiworkflowrc` names as `doc_phase.plan`: the run loop's doc phase is "read this and execute
it", working from the whole slice's merged diff.

**The docs are written before the push.** This phase comes after the slice review and the wrap-up,
whose commits are in its diff, and before the slice is delivered: the driver pushes what it writes
together with the code, in the slice's one push of each repo the slice changed
([`slice-delivery.md`](slice-delivery.md)), and nothing pushes an edit of any other repo.
Acceptance checks the deployed stage after that. So the merged tree is what this phase describes. It
has no build, no rollout and no criterion's verdict to go by, and waits for none. A finding of
Acceptance's that becomes a phase brings this phase back, for that phase's diff alone, and what the
finding proved wrong in the docs is corrected then.

Work the diff, not a checklist. A surface below is owed an update only when the slice's changes
actually reached it.

## The surfaces

### 1. `apps/projects/docs/` and `docs/`

Small topic docs, one subject each: one on an app sits in that app's own `docs/`, Core's in
`apps/core/docs/`, the fleet's MCP server's in `apps/mcp/docs/`, Agents' in `apps/agents/docs/` and
today's app's in `apps/projects/docs/`, where the side of Agents that is built inside it has its pages too,
and one on the whole repository in `docs/`, beside this plan.
An app's new `docs/` folder comes with its component in `.kubecoder/project.yaml`, `docs:<app>`
([`suites.md`](suites.md#the-gate)). The design record in `../PilotAppSpecs/design/` is the input the
application is built from, not its documentation: as slices build what it describes, the design
*as built* lands in topic docs here (the record and its schema, the block DSL, the MCP tools, the
sidecar protocol, the server's jobs, the deployment), and a topic doc never points a reader at the
design record for how something works. This repo is public and the spec repo is not, so a doc here
has to stand on its own.

The change discipline, this plan, the suites, the delivery and the slice testing strategy live in
`docs/`. A slice that changes what they describe (a service that is now runnable, a live check that is
now written, a deployment that now exists) updates them. Acceptance works from them right after this
phase, so a check the slice's own acceptance needs is on the page by then. They hold what is the same
for every app. What is one app's alone stands in that app's own `docs/`, binds as they do and is
updated by the same rule. Of today's app these are its rules for a change,
[`change-rules.md`](../apps/projects/docs/change-rules.md), and its live checks,
[`live-checks.md`](../apps/projects/docs/live-checks.md).

### 2. The decisions and the design record

A decision the operator ruled in the slice's triage, planning or run, an item of
`understanding.md` §5's open list settled among them, is a row in `../PilotAppSpecs/decisions.md`,
per the rules at its head: its text in the topic doc here that describes what the slice built, the
row pointing there, and a passage of the design record it overrules marked `(→ DNNN)`. A pending
row the slice built moves the same way, its text out of *Pending decisions*. **Take the id by
reading `decisions.md` at append time**, never from a number the plan or the slice folder names:
the spec repo is one working tree shared by parallel sessions, and a duplicate id is not
self-correcting. A doc here cites a decision by its bare id, with no link, and states what it rules
in its own words.

Beyond those markers and a correction, the design record changes through a proposal, not here. What
this pass owes it besides is the settled item off §5, and the pages of `features/` that
`features.md` indexes brought in line where the slice delivers something it names differently. Only
what the operator ruled goes in; a divergence nobody ruled on is named in the close-out report
instead. A correction (D015, `CLAUDE.md`) this pass makes itself only where it is a plain error — a
wrong citation, a stale cross-reference, a typo; a passage the build departed from is such a
divergence, and the operator's word on it in the close-out corrects it.

### 3. `README.md`

The public face: what Pilot is and its shape. A slice that changes either (a part added or gone, or
how Pilot is run or deployed) keeps it true. Its status line is no slice's to change.

### 4. `CLAUDE.md`

Loaded every turn by every agent the pipeline spawns, so it stays at about one screen and states
each fact once. This phase leaves it alone unless a standing rule it states changes, or a new
topic doc takes its one line under Key documentation: what a slice built goes into a topic doc, never
into `CLAUDE.md`. When a new standing rule belongs there, something else moves out to a topic doc so
that the file does not grow. Nothing the pipeline reads by machine goes in it; that is
`.aiworkflowrc`'s job.

### 5. Consumers in other repos

The brain's skills live in `pvginkel/PilotProjects`, the deploy chart in `pvginkel/PilotDeploy`,
and the dev workflow Pilot drives in `pvginkel/AIWorkflow`. A slice whose phases target one keeps
that repo's docs in those phases, by its own rules, AIWorkflow's `CLAUDE.md` putting a plugin
version and a changelog entry with every change. A repo the slice's own phases changed is then this
phase's to update, as PilotApp is: it brings that repo's docs in line with what the slice shipped
and reconciles them, by the same rules. This phase edits none of the repos the slice did not touch:
a slice that changed a surface they depend on, or anything a deployment has to follow, names it in
the close-out report so the operator can file the change against its owner.

**Two texts there are on today's app, and this phase checks them whatever the slice's phases
touched**: the skill `kubecoder:pilot-usage`, in KubeCoderConfig, and the tutorial of a view's state,
which that skill and PilotProjects' `rules/views.md` both hold. What they carry, which change owes
them an update and where the edit is made is in the app's own rules, which bind as this page does:
[The usage skill and the view's
tutorial](../apps/projects/docs/change-rules.md#the-usage-skill-and-the-views-tutorial).

### 6. The feature ledger

`../PilotAppSpecs/design/feature-ledger.md` is where the delivery of every feature in `features/`
stands: a row per feature and sub-feature, the slices of `implementation-plan.md` §3 that build it,
its status. **Every slice owes this surface**, whatever else it changed. From the diff and the
slice's acceptance criteria, which have no verdict yet, for each row that names the slice: shipped
in full and this was its last slice, `delivered <date>`, the day of this phase, which the ledger
takes for the day the slice closes; shipped, with other
slices still to come, `partial`. A feature the slice planned but did not ship is never left
`planned` under a closed slice and never ticked: take it out of the slice's Features cell in §3
(`(not …)`), set the row `unplanned`, and say in its note which slice left it out and that the
close-out report names it, so the close-out session can place or drop it. Where a slice leaves out
one aspect of a feature whose every slice has then shipped, the row stays `partial` and its Feature
cell carries `(unplaced: <the aspect>)` right after the id, the close-out report naming the aspect;
a sub-feature a card outside PilotApp's slices delivers is marked `(placed: <card>)`, and its parent
may stay `partial` (the marks' rules are on the ledger's page). `python3
../PilotAppSpecs/design/tools/check_ledger.py` lists what is owed and what disagrees; it is a gate
below.

## What "up to date" means here

**State the design as it is**, as implemented, not as the slice planned it. Where the
implementation diverged from the plan or from the design record, the doc describes what shipped,
and the close-out report names the divergence. No changelog entries, no "as of slice NNN", no
tombstones for superseded conventions: rewrite the doc instead, per
[`change-discipline.md`](change-discipline.md).

**A page taken past 1,000 lines is split.** That is the limit for source, tests and Markdown alike,
and a page this phase takes past it, in any repo, is split in the same pass along its sections, into
pages of about two thirds of the limit; what pointed at the page then points at the page that holds
what it named.

**Ground every claim in the shipped source.** A doc sentence that cannot be checked against the
merged tree does not go in.

**Nothing private goes in.** No excerpt of a real project, chat, transcript or decision document,
and no secret: examples are invented
([`change-discipline.md`](change-discipline.md#public-code-private-specs)). The slice review is over
when this phase writes, and the scan before the push knows the patterns of credentials alone, so
nobody else reads these commits for it before they are public.

**No slice keeps a status line**, in `README.md`, `CLAUDE.md` or the design record: what a slice
built is stated in the topic doc that describes it, and a list of what is in, appended to at each
slice, is a live snapshot on a standing page, which `CLAUDE.md`'s rule on corrections drops.

## Gates

```bash
kc project build      # green, as before: the doc phase must not have moved code
kc project lint --project docs:root   # green: every link of every page leads somewhere, and no transcript is in the tree
python3 ../PilotAppSpecs/design/tools/check_ledger.py --shipping NNN   # 0 errors: the feature ledger agrees with the record
```

The ledger check counts a slice as shipped once its folder is in `slices/completed/`, where the
run moves it when the slice completes, after this phase. `--shipping NNN`, with the slice's number,
counts the running slice as shipped, so that the rows this phase ticks are not errors and a real
mistake is not lost among them; this phase runs it that way.

Then commit, and push nothing. If the design record or the slice's own folder in `../PilotAppSpecs`
needs anything, commit there separately: it is a separate git repo, and a working tree shared by
parallel sessions, so stage files by name.

## When there is little to do

A slice that changed no design, no convention and no reader-facing surface owes nothing here but
the feature ledger, and saying so plainly is the correct outcome. Do not invent doc work to fill
the phase.
