# The address and the history

The address bar and the browser's history are [the shell's](shell.md) alone (D453). An app in a frame has a
router, whose history is the shell's over [the frame's connection](frame-library.md#the-history): a move in the
app shows in the address bar, and Back and forward show in the app. At the end of each the address, the frame
that shows and the place where its app is agree.

`src/lib/address.ts` has it. A path here that begins with `src/` or `tests/` counts from `apps/core/frontend/`.

## Whose an address is

- **An app's** are its `address` in [the list](shell.md#the-list-of-the-apps) and what is under it, `/harbour`
  and `/harbour/ships/7` and not `/harbours`.
- **The bare address, `/`, leads to the first entry of the navigation**, with the query and what is behind the
  `#` as they were written.
- **`/profile` is the shell's own.** Every other address shows "Not Found" under the bar.
- **The shell never writes an address anew.** What is in one means something to its app alone, so the characters
  stay as they came. By itself a router writes the address that it starts at in a form of its own, which the
  library's `keptAsWritten()` keeps both the shell's and an app's from.

**A frame's page is at another address than the one in the address bar**, `/ui/harbour/ships/7` for
`/harbour/ships/7`. Where somebody opens an app's page by that one, by itself, the library leads the browser to
the address under the shell.

## An entry of the browser's history

The state of an entry is the shell's, and has what belongs to the app in a field of its own:

| Field | What it is |
|---|---|
| `note` | what the app keeps at the entry. The shell never looks into it, and an app that is given the entry back gets it whole, after a reload of the page too. A long one is fine: one of 200 kB comes back whole |
| `key` | the entry's own name |
| `typed` | the address was typed into the open page, and nothing has been written there since |
| `overHome` | on a phone, [the profile page](#the-profile-page-on-a-phone) lies over the home there |

The router adds `__TSR_key` and `__TSR_index`, the entry's place among the others.

## The moves

**Each move that the frame didn't make has a number**, one more than the last: a press on an entry, a link from
elsewhere, Back and forward. The frame that shows is told its new place with it. What a frame asks for comes
with the number that it knew last, and is dropped where that isn't the newest, since the person has gone on
meanwhile. So no late word of a frame's undoes a newer move. A hidden frame is told of no move, so nothing that
it asks of the address is done, and it is told its place as it is shown again.

An app asks for three things:

- **A move:** an address, whether it adds an entry or takes the place of the one that is there, and a note. The
  address can be the one that it has already, as for a picker that Back closes. Several in one go stay several,
  in their order.
- **A step back or forward**, by one entry or more. The shell makes it, and the app's router stays where it is
  until it is told the new place.
- **A link to an address that isn't the app's:** the shell goes there, to another app's frame or to a page of
  its own, and the app stays where it is.

**With its place an app is told how the person came there**, which a frame can't tell by its own page:

| `arrival()` | The person came |
|---|---|
| `opened` | by loading the page at the address, from a link elsewhere or by typing it into another page |
| `typed` | by typing the address into the open page. It stays so at each return to the entry, until something is written there or the page is loaded again |
| `moved` | by a move in Pilot |
| `returned` | by Back or forward |
| `reloaded` | by loading the page again there, as by F5, or [the app's page alone](shell.md#reloads-and-versions) |

**A plain link in a frame, which no router took, makes the browser load the shell's page into the frame.** That
page finds itself in one, draws nothing and hands its address to the shell around it
(`src/lib/leave-the-frame.ts`), which goes there and puts the app's page back in its frame. The browser adds an
entry of its own for it, under the shell's, and the Back that goes over that one does nothing.

## A press on an entry

**A press on an entry of the navigation leads to where the person was in it last**, and adds an entry to the
browser's history, without the note that the old one had (`src/hooks/use-entry-press.ts`). The place is kept for
each entry and each tab of the browser, through a reload too (`src/lib/last-places.ts`). A press on the entry
that the page is in does nothing.

**An old address that the app writes anew is no such place.** An address that the page is led to, as by a link, can be
one of which the app knows a newer form, and that can be in another entry. So where the app's first word there is an
address in its place, the entry of the one before leads to where the person was before that, and for this the last two
places of each entry are kept. What an app writes itself is a place as any other: today's app writes [the project's
address first](../../projects/docs/ui.md#the-addresses) where Chat or the dashboard lies over one.

**An app can name another way.** Where its app has a frame, the shell asks it first, and waits a second at most.
The app answers with an address, which adds an entry or takes the place of the one that is there, or with Back.
Without an answer the press goes to the last place. The shell knows nothing of why an app has a way of its own.

An app that isn't shown has no say over the entry that is there, which is another app's: an address of its own
adds an entry whatever it says, and its Back leads to the last place.

**Off a phone an entry is a link to that last place**, so a press with a key held or with the middle button is
the browser's own, which opens it where the browser opens a link.

## The profile page on a phone

On a phone the profile page lies over the home, the first entry of the navigation, so that Back and its arrow
lead there. Where it was opened cold, by its address, the shell puts that entry under it
(`src/hooks/use-over-home.ts`).

## Testing it

In `tests/shell/`, `address.spec.ts` has the moves of an app in its frame, `entries.spec.ts` the presses on an
entry, and `races.spec.ts` what crosses on the way: a press or a Back while a page still loads, or while a word
of a frame's is under way. `kept-page.spec.ts` has Back to a page of Pilot's that the browser kept whole, with the
app in its frame as it was left. `src/lib/address.browser.test.tsx` has the shell's side without a frame, and [the
library's suite](frame-library.md#its-suite) the frame's.
