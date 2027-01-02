# pilot-agents-ui, what a page shows of Agents

The React parts of Agents' that a page of any app can mount: the usage ring, with its popover and its
pre-approvals (D431). It is the TypeScript library `pilot-agents-ui`, in `apps/agents/libs/ui`, on the parts of
[`pilot-ui`](../../../docs/pilot-ui.md). There is nothing else of Agents: no backend, no database and no image.
What the ring shows and what its presses do is [today's app's](../../projects/docs/usage.md). **One page mounts it,
[the shell](../../core/docs/shell.md#the-bar)**, for which it is on every screen of Pilot's. On this page a
path that begins with `src/` or `tests/` counts from the library's folder.

| A page imports | What it is |
|---|---|
| `UsageRing` | the ring as a page mounts it |
| `useUsageTold` | the following of the usage, for as long as the page is open |
| `UsageButton` | the ring as it is drawn, on the usage that it is given, for a page's unit tests |
| `AgentsClient`, `PageEvents`, `Press`, `Usage`, `OverruleKind` | the types of what goes in |
| `pilot-agents-ui/styles.css` | its looks |
| `pilot-agents-ui/testing/usage` | `usageOf()` and `usageLimit()`, a week's usage, invented, for a test |

## What the page hands it

**The library calls nobody by itself, and takes what it needs from the page** (`src/page.ts`):

- **`agents`, the client of Agents' API**, by three calls: `usage()`, `giveOverrule()` and
  `takeBackOverrule()`. A component calls the app that it belongs to, from whichever app's page it is built
  into, and never the API of that app. So the page hands it a client under a name that says whose API it is. A
  refused call rejects with the API's words. The two that write end once what the page shows is read again, so
  that a press waits until what it did is on the screen.
- **`press`, the page's one press that writes.** While another press of the page waits, one here does
  nothing. The ring has no lock of its own, since two locks would let two presses through.
- **`layer`, where the popover stands** in [Esc's order](../../../docs/pilot-ui.md#esc).
- **The page's events**, to `useUsageTold()`: whether its stream is up, and a way to listen. It hears
  `usage_changed`, writes the event's body over the read, and reads again each time the stream comes up. A page
  calls it where it lasts for as long as the page is open, and not beside the ring: a phone shows the ring on
  one screen alone, and it has the figure of now as that screen is back.
- **The page's query client.** The usage is a query of TanStack Query's, under the key `['agents', 'usage']`,
  and a refused press is toasted by what the page has for every mutation: the library shows no error.

**The stylesheet comes beside `pilot-ui`'s**, before or after it. Where a rule of the ring's has to win over one
of `pilot-ui`'s or of the page's bar, it does so by its weight, so the order of the sheets doesn't matter. The
page's own two parts of the look are how far the ring stands from what is beside it, and a bar that is
positioned, which the popover spans on a phone.

## The ring

`UsageRing` (`src/usage-ring.tsx`, `shell.usage`) is the week's share of the subscription's quota, for the blue
bar of a page. It is a readout and never an alert: the halt is the gold bar's. It is white in both themes, a
soft amber from 75% and a soft red from 90%, by the share as it is and not as it rounds, its filled part
outlined in its own colour, darker, with a notch in the bar's blue where the work next stops, none once running
the quota out is given. It has no figure and no tooltip; its accessible name says the share, "The week's usage:
62% of the quota", or "The week's usage: no figure to show" while there is none and the ring is empty.

A press opens its popover (`Popover`, `.usage-pop`), on the plain popover surface, 360px wide, and on a phone
across the page under the bar, 8px in from each side and 420px at most. An open one follows the usage as it
moves. It holds:

- "The plan's limits", with ", as of 14:20" after it while the reading is stale: a line per limit, its name,
  its reset and its share over its bar, the bar in the ring's amber and red. The names are "Week, all models",
  "Week, <model>", "Five hours" and, for one that Pilot has no words for, the usage endpoint's own, or "Another
  limit" where it gives none (`usageLimitName()`, `src/words.ts`). A reset is to the nearest minute, "resets
  Thu 10:00" for a week from today on, and dated beyond that and once it has passed (`resetFormat()`). Before
  any figures it says "No figures to show yet".
- "The week by product", where the endpoint lists some: a row each, its bar between the name and the share,
  always the primary.
- "When the week reaches 90%" (`src/usage-ahead.tsx`), the share of the week's next halt, where something may be
  pre-approved for it ([`usage.md`](../../projects/docs/usage.md#ahead-of-its-halt)): two buttons, the
  allowance's and running the quota out, in the gold bar's words for them, "Go on to 95%" and "Run it out". The
  one given is drawn as given, `.btn-soft` with a check, and a press on it takes it back; a press on the other
  gives that one in its place. At the second limit "Run it out" stands alone, in its own half and place. The
  check, and the spinner of a press that waits, hang off the label, so that a press moves nothing. The press
  waits until the week's usage is read again, after a refusal too, so that the section then shows what is so
  (`src/use-usage-ahead.ts`). One that lands shows no toast.

## Taking it, and changing it

**An app takes it as [any React library](../../../docs/pilot-ui.md#taking-the-library)**, by its name with the
path to it in its `package.json`, `"pilot-agents-ui": "file:../../agents/libs/ui"`, beside `pilot-ui`, which is
a peer. It has `agents` on its line in `apps/dependencies.toml`, and its image copies the library too. Core takes no
app's library, and has this one by an exception of that file, for [one folder
alone](../../core/docs/shell.md#what-the-shell-has-of-todays-app).

**The types of what the client answers are the library's own** (`src/usage.ts`), since a library takes nothing
out of an app. The type check of the app that hands it the client holds them to the API: the shell's client goes by
the types of today's app's own description, so that a schema that changed fails there.

**A change of it** runs its own tests at a phase's gate, by the component `agents-libs:ui`
([`suites.md`](../../../docs/suites.md#the-gate)), and in the build those and every suite and image of the apps
that use it ([`deployment.md`](../../../docs/deployment.md#the-parts-a-build-runs)).

## Its suite

```bash
kc project test --project agents-libs:ui
cexec modern-app sh -c 'cd apps/agents/libs/ui && pnpm test:unit src/usage-popover.browser.test.tsx'   # a targeted check
```

It is Vitest's, as [`pilot-ui`'s](../../../docs/pilot-ui.md#its-suite): in Node and in a headless Chromium, on
one worker and with no lock. The ring is drawn in a bar of the suite's own (`tests/bar.tsx`), on the light theme.
`src/styles.browser.test.tsx` compares every computed style of every part with the library's stylesheet read
last and read first.

**A test here has no query client** (D389), so what fetches is proven in the browser suite of today's app, which has
the real shell and answers the calls, by its [specs of the ring](../../projects/docs/usage.md#testing-it).
