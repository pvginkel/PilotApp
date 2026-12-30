# What stands now

What an app has Core show to people for as long as it holds (D416, D418): **a badge**, the dot at an entry of
Pilot's navigation for one person, and **a condition**, which the gold bar shows to everyone. An app sends
whole lists of them, Core keeps what is so now and no history, and a page reads it.

The shapes are in the module `lists` of the [client package](client-package.md), which also [sends the
lists](client-package.md#sending-what-stands). Today's app sends none: [its gold
bar](../../projects/docs/ui.md#the-shell) and [the dot at Chat](../../projects/docs/chat-screen.md#the-tab-and-its-dot)
are that app's own. A path here that begins with `backend/` counts from `apps/core/`.

## A list

**An app sends all that one source of its own has now**, by `PUT /api/core/apps/<name>/badges` or `PUT
/api/core/apps/<name>/conditions` (`backend/app/api/badges.py`, `conditions.py`), a `204`:

```json
{"source": "example/replies", "user_id": null, "badges": [{"user_id": "<a User's id>", "entry": "example"}]}
```

- **A source is an origin within the app** that keeps a list of its own, as its unread replies. Its name
  begins with the app's and a slash, as [a channel's](channels.md#a-channel) does. It comes into being with
  its first list and stays. So an app that gives one up sends it an empty list first, since Core keeps the
  last one that it got.
- **A list takes the place of what it is about, and of nothing else:** the source's conditions, or its
  badges. A list of badges can be about one person alone, whom the `user_id` beside the source names. It is
  then all that the source has for them, and the other people's stay. The field has to be there, `null` for
  everybody's.
- **What is in two lists, one behind the other, stays the same one**, with what differs written over: a badge
  by its person and its entry, a condition by its key.
- **It is taken whole or not at all.** A list that can't be meant is a `400` that says what is wrong with it,
  and Core goes on with the one it had. That is a list of a source that isn't the app's, one with the same
  badge or condition twice, and what is below under each.
- **Lists of one source are taken one after the other**, also where they come at the same moment.
- **Only the app itself sends one**, by the rule for [how it is](events.md#how-the-apps-are).

**An app sends a list after every change, at its start and every few minutes.** A list that got lost is made
good by the next, so neither side keeps track of the other.

## A badge

It is one source's, for one person, and names the entry that gets the dot by a word. Core keeps the word and
doesn't check it. An entry has its dot while one source at least lists it for that person, and Core clears
none by itself.

A list is refused that names somebody whom Core doesn't know, Pilot or a service user, and one that is about
one person and has a badge for another. The answer says whom.

## A condition

Its words are finished, but for the moments in them, which the page writes in the clock of whoever reads:

| Field | What it is |
|---|---|
| `key` | the app's own name for it, which its source has once |
| `weight` | a whole number, the larger the heavier |
| `icon` | one of `server-off`, `refresh-cw`, `octagon-pause` and `hourglass`, by Lucide's names |
| `words` | what holds, in a few words. The page can write since when behind them |
| `title` | what holds, as the begin of the whole line. The page writes since when behind it |
| `detail` | the rest of the line, as parts in their order: each a text, or a moment, `{"at": …}` |
| `since` | when it began. As every moment here it has a time zone |
| `button` | the one thing that can be done about it, or `null` |

**A button has `words`, `does` and `address`:** what it says, what a press would do, for its tooltip, and what
a press calls. The address has to be in the app's own API, `/api/<name>/…`, else the list is refused, and so
is one with a `..` or a backslash in it, by which a browser would get to another app's. What a press sends and
what the app answers to it are at `ConditionButtonSchema` in the package.

**Another icon is a change of the code**, in `ConditionIcon` of the package and by a migration of the type
`condition_icon`, since a page has to have the picture.

## What a page reads

- **`GET /api/core/ui/badges`** answers `{"entries": […]}`: the entries that have a dot for whoever is signed
  in, each once, however many sources list it. Somebody who hasn't chosen a handle yet has none.
- **`GET /api/core/ui/conditions`** answers `{"conditions": […]}`: those of every source, the heaviest first,
  and of two alike the one that has stood longest. Each has an `id` of Core's on top, since two sources can
  have the same key.

### How a page hears of a change

**Core tells the pages on two channels of its own**, each a page's to [ask for](channels.md#a-pages-stream):

| Channel | Its event | Who has it |
|---|---|---|
| `core/conditions` | `conditions_changed` | every page that asks for it |
| `core/badges/<handle>` | `badges_changed` | the pages of the person with that handle, which ask for it |

**The event says nothing of what changed:** the page reads again. It goes out behind the commit of the list,
and only where something changed, for badges to those people alone whose own did. Where Core ends between
the two, the pages' streams end with it, and each page reads again once it is back.

## The tables

| Table | What a row is |
|---|---|
| `sources` | a source, by its name. Its app is the one that the name begins with, and is no column |
| `badges` | a source, a User and an entry, once each |
| `conditions` | a source and a key, once each, with the fields above. `detail` is JSON, and the button's three columns are all there or none |

**A badge goes with its User**, so that [a move of the Users](../../../docs/data-moves.md) can put others in
their place. Each app sends its lists again at its next start.

The code holds what the database can't: that a badge is a person's, that a source's name begins with the name
of an app on Core's list, and that a button's address is in that app's API (`BadgesService`, `SourcesService`
and `ConditionsService`, in `backend/app/services/`).

## Testing it

In `backend/tests/`, `api/test_lists.py`, `test_badges.py` and `test_conditions.py` pin the routes, a Core that
ends between the commit and the event among them. `services/test_badges_service.py`,
`test_conditions_service.py` and `test_sources_service.py` pin what becomes of a list, and `models/` what the
database holds. `test_tiny_app_lists.py` has the [tiny app](channels.md#testing-it) send its lists by the
client package, while Core is away too. `support/lists.py` has lists for a test. The badges beside a move of
the Users are in the suite of [the moves](../../../docs/data-moves.md).
