# The shell

Core's page is the shell: it has what every screen of Pilot's shares, and shows each app's page in a frame of
its own (D415, D419). The bar with the navigation, the gold bar, the usage ring, the avatar's menu, the
toasts, the profile page, the sign-in, the address bar and the one stream of events are the shell's. What stands
under the bar is an app's.

**Pilot's address leads to it.** Core's page server answers every address with the shell, but for those of an API,
of an app's own page and of what [stands outside the shell](#the-list-of-the-apps)
([`deployment.md`](../../../docs/deployment.md#the-sites-door)). One app stands in it, today's, as Projects, with
Chat and the dashboard at entries of their own. [The dev stack](../../../docs/slice-test-plan.md#the-dev-stack) has
the two together, and [one command](shell-tests.md#looking-at-the-shell) starts the shell with a tiny app in place
of today's.

A path here that begins with `src/`, `tests/` or `other-apps/` counts from `apps/core/frontend/`, and one that
begins with `backend/` from `apps/core/`. These have pages of their own:

| What | Where |
|---|---|
| The address bar, the browser's history, and where a press on an entry leads | [`shell-address.md`](shell-address.md) |
| What an app's page does to stand in a frame | [`frame-library.md`](frame-library.md) |
| How a person is signed in, and stays so | [`sign-in.md`](sign-in.md#the-shell-and-its-sign-in) |
| The one stream, and who hears what | [`channels.md`](channels.md#the-shells-stream) |
| The dots of the navigation and the gold bar | [`what-stands.md`](what-stands.md#what-the-shell-draws) |
| This browser's notifications, and how a push shows | [`notifications.md`](../../projects/docs/notifications.md#a-browsers-subscription) of today's app |
| The usage ring | [`pilot-agents-ui.md`](../../agents/docs/pilot-agents-ui.md) |
| The two suites, and the tiny app that stands in the frames there | [`shell-tests.md`](shell-tests.md) |

## The list of the apps

**`other-apps/apps.json` is the one list of the apps beside Core**, in the order of the navigation (D427). It is
built into the page (`src/lib/apps.ts`), and Core's backend reads the same file as it loads
(`backend/app/app_config.py`). All that either knows of an app stands there, so the shell draws its bar with no
app running, and has no code about one. As the invented harbour of the tests has it, the icon cut short:

```json
{
  "name": "harbour",
  "client_setting": "HARBOUR_CLIENT_ID",
  "title": "Harbour",
  "address": "/harbour",
  "page": "/ui/harbour",
  "outside": ["/radar/"],
  "entries": [
    {
      "title": "Harbour",
      "address": "/harbour",
      "phone": true,
      "badge": { "entry": "harbour", "dot": "Unread message", "says": "a message unread" },
      "icon": "<svg viewBox=\"0 0 24 24\" …></svg>"
    }
  ]
}
```

| Field | What it says |
|---|---|
| `name` | the app's name in its API's addresses, its channels and its sources |
| `client_setting` | the setting of Core's backend that names the client by which the app [signs in as itself](events.md#how-the-apps-are). An app with no backend has none |
| `title` | the app's name for a person, where it doesn't answer, and its frame's |
| `address` | what the app's addresses in the address bar begin with |
| `page` | where the app's own page is, which its frame loads |
| `outside` | the app's addresses whose pages stand outside the shell, in tabs of their own, as the editors' `/code/` of today's app. An app with none has no such field |
| `entries` | its entries in the navigation: each a title, the first address in it, whether a phone's navigation has it, its icon, and the badge that it may have |
| `badge` | `entry`, the word by which [the app's list](what-stands.md#a-badge) names it, and how a screen reader is told of the dot: `dot` in the top bar, `says` after the entry's name on a phone |
| `icon` | an SVG, whole, in the colour of the text around it, and never an address in the app |

Core's backend takes the first two and leaves the rest alone. Its image has the file at the same place beside
its own folder, and the image's build is red without it.

**Another app is an entry there, its routes at the page server and, where it has a backend, its client's setting
on each stage.** The routes are written by hand in `routes.conf`, in the same folder
([`deployment.md`](../../../docs/deployment.md#the-sites-door)). `tests/nginx.spec.ts` is red where the two
don't fit, as where an app's page, its API and what it has outside the shell don't go to one server, and where an
app's address is one of the page server's, of the shell's or of another app's outside it.

## What the shell has of today's app

**What else the shell knows of an app stands in `src/exceptions/`**, all of it today's app's:

- [the usage ring](#the-bar), which is Agents' library's. This is the one folder of Core's that may take it
  ([`change-discipline.md`](../../../docs/change-discipline.md#what-an-app-takes-from-outside-its-folder)), its
  stylesheet by `exceptions.css`;
- this browser's notifications: [the offer](#the-bar), [the row of the profile page](#the-profile-page) and what
  a sign-out does with them;
- the row *Join projects started on my behalf*;
- the two settings for [what Enter does](#what-enter-does-in-a-chat) in a chat;
- what the browser [kept for these before the page was Core's](#what-the-browser-keeps-for-the-shell).

**These call today's app's own API**, under `/api/projects/ui/`, by one client (`projects-client.ts`), an exception to
the rule that a page calls [the internal API of its own app](api.md#the-addresses) alone (D427, D450). The devices whose
notifications are turned on are that app's too, so the shell asks it about this browser's (D509). The calls
and their shapes are a part of that app's description, `projects-api.json`: `scripts/regenerate-openapi.py
--frontend` writes it anew for the calls that it names, and the shell's types are made from it. So a change of one
of them over there fails [today's backend's suite](../../projects/docs/change-rules.md#the-apis-addresses) until
the file is written anew, and the shell's type check where the shell doesn't fit it.

**The shell stands without what it can't read there.** Where today's app doesn't answer, a read is made again every
five seconds until it does, since nobody says that it is back. One that the app refused isn't. Such a read neither
counts as [a slow connection](#a-connection-that-is-down-or-slow) nor has a write at Core wait for it. A press does
count as one.

## The frames

`useFrames()` (`src/hooks/use-frames.ts`) has the frames, and `AppFrameView`
(`src/components/shell/app-frame.tsx`) is one, with its connection to the page in it.

- **A frame is made at the first visit to its app and stays for as long as the shell is open.** It loads the
  app's page at the address asked for, and its `src` is never changed after that. Out of view it is hidden with
  `display: none`, so that no field in it keeps the focus, and is told that it is. Shown again it is as it was
  left.
- **Nobody sees a page in a frame before the app has connected and said what it wants of the shell.** Until then
  the frame is there at its full size and can't be seen, also where the person went on to another app meanwhile,
  since a page that opens with no size takes itself for a phone's.
- **A page that goes out of its frame by itself is out of sight from that moment on**, as one that the browser's
  menu loads again there. Whatever comes in its place has to connect before anybody sees it, as the first did.
- **An app that hasn't done so within five seconds counts as one that doesn't answer**, whatever page the frame
  got, as the page server's error where the app is away. The seconds begin anew once that page has loaded. **A page
  that has come and whose files are still on their way has 30 seconds**, as over a slow line: that one answers. How
  much of a file is there nobody can read from outside it, so the shell goes by the page alone.
- **Where an app doesn't answer the bar and the navigation stay** (D507). In its place stands "Harbour doesn't
  answer", by its title, and "Pilot tries again until it does." A new frame takes the place of the old one a second
  later, and the next ones 2, 4 and then every 5 seconds after the page before has loaded, or after 30 seconds
  where it hasn't, until the app answers. It opens at the address of that moment, and nobody has to press
  anything.
- **What a page in a frame has asked for goes with it.** Where the app's page is loaded again in the same frame,
  or another frame takes its place, its wishes, its dialog and its presses are gone at once, so that no dialog
  of a page that is gone keeps the shell dark. The new page connects as a new one, and asks for its channels
  anew. Its toasts stay.

## What an app has of the shell's page

**The shell shows only what the app in view asked for** (D453). An app says it by
[`want()`](frame-library.md#the-shells-page), and it holds while its frame shows: the shell takes it away as
another app or a page of its own shows, and puts it back with the frame. The app does nothing for that.

| What | Without a word of the app's |
|---|---|
| The page's title, which the browser's tab has | the shell's own |
| Whether the navigation at a phone's foot shows | it does, once the app can be seen. It also does where the app doesn't answer, or a phone would have no way out |
| Whether the bar of a phone's home shows at the page's top | it doesn't |
| That a modal dialog of the app's is open | none is |

Off a phone the top bar with the navigation always stands.

**Nothing covers an open page while its app's server alone is away** (D511). The shell isn't told of it: a press in
the app then fails with its message, and the app reads its data again once its server is back. [The
tint](#a-connection-that-is-down-or-slow) is for the connection to Core and for a call that is slow.

**Under a modal dialog of an app's the shell's own parts are as dark as the app's page** (D505), so that the two
look like one page under it (`src/components/shell/dimmed.tsx`). A press there is one beside the dialog: the app
hears of it and does what it does at any such press, and nothing else happens. The shell's parts are `inert`
meanwhile, so that none takes a key or the focus. A toast and a dialog of the shell's own stand over both.

**The toasts of every app are the shell's to draw**, those of an app out of view too
(`src/hooks/use-app-toasts.ts`). One with a name takes the place of the last that the same app gave that name,
and the same name in two apps is two toasts. An error's detail can be copied from its toast where the stage lets
a page show such, `expose_internals` of `GET /api/core/ui/ui-setup`. A toast stands for 15 seconds where the app
names no other time.

## The bar

- **Off a phone, the top bar** (`src/components/shell/bars.tsx`): Pilot's mark and name, the navigation as an
  icon for each entry, its name the tooltip (D347), the gold bar's badges, the usage ring, and the avatar.
- **On a phone** the navigation is a tab line at the foot, with the entries that are for one, and the gold bar a
  line for each condition at the top (D193). Pilot's name, the usage ring and the avatar stand in the head of its home,
  where the app in view asks for that bar.
- **The usage ring** is the week's share of the subscription's quota
  ([`usage.md`](../../projects/docs/usage.md#the-weeks-usage)). [Agents'
  library](../../agents/docs/pilot-agents-ui.md) draws it with its popover, and the shell mounts it
  (`src/exceptions/usage-ring.tsx`) with a client of the app that has the usage, with the one press that writes, and
  with its place in Esc's order, under all else of the shell's. It follows the channel `projects/usage` for as long
  as the page is open, so that a phone's ring stands at the newest figure as the home is back.
- **Over all of it stands the offer of this browser's notifications**, a gold line across the page's top, until the
  person has answered it in that browser ([`notifications.md`](../../projects/docs/notifications.md#the-offer)).
- **The avatar's menu** has the person's name, the theme, the size of the UI, Profile and Sign out. It names no
  commit of Pilot's (D506). Its slider for the size (`src/components/shell/size-slider.tsx`) zooms the page at once by
  the keys and by a tap, and once let go where it is dragged, so that the page doesn't scale under the pointer. Sign
  out first takes [this browser's push subscription](../../projects/docs/notifications.md#a-browsers-subscription) away.

**At a first sign-in the shell asks for the handle** (`src/components/people/handle-step.tsx`), under the bar,
and on a phone under the home's head, whose menu works there too, so that a person can leave before they choose (D013). The step starts anew as the window crosses a phone's width, without what
was typed. Until the person [has a handle](people.md#a-persons-calls) no frame is made, and neither the
navigation, the ring, the offer nor Profile is there. The step has the handle that Core proposes in its field, a
refusal of Core's is a toast that leaves what was typed, and the address that the person asked for opens once it is
chosen.

## The profile page

**It is at `/profile`, opened from the avatar's menu, and stands alone** (D507; `src/routes/profile.tsx`): the
person's name and their handle, which never changes, and under them a row for each switch:

| Switch | Who has it |
|---|---|
| *Notify me on this device* | this browser and today's app ([`notifications.md`](../../projects/docs/notifications.md#a-browsers-subscription)) |
| *Send me alarms* | [Core](people.md#a-persons-calls) |
| *Join projects started on my behalf* | today's app ([`projects.md`](../../projects/docs/projects.md)). Its place is empty until it is read |
| the two for [Enter](#what-enter-does-in-a-chat) | this browser |

Back leads to the app as it was. On a phone it lies over the home, with an arrow back alone at the top-left, which
has no dot for what waits in an app.

### What Enter does in a chat

**A person picks for each of two kinds of chat whether Enter or Ctrl+Enter sends** (D508): the chat of a project
or a draft, and Chat. At first Enter breaks the line and Ctrl+Enter, Cmd+Enter on a Mac, sends, and switched
over it is the other way round. Every other field has Ctrl+Enter.

The shell writes the pick into the browser's local storage, as `pilot.enter-sends` (`src/exceptions/enter.ts`):

```json
{ "project": false, "chat": true }
```

**The name and the fields are what an app's chats are written against.** True is where Enter sends. An entry or
a field that is missing is false. An app reads it by itself, and hears of a pick by the browser's `storage`
event on its own window. Nothing of it goes by the frame's connection. [The chats of today's
app](../../projects/docs/chats.md) go by it.

**The list of keys, which `?` opens, says what holds in this browser** (`src/components/shell/keys-list.tsx`).

## The focus, the keys and the presses

The shell and the apps in its frames share them as one page would (D475).

- **The focus is in the app that shows** while nothing of the shell's own is open, or in the shell's own screen
  where that shows (`src/hooks/use-focus-place.ts`). The shell gives it there as another screen shows, as the
  last menu, popover or dialog of its own closes, and as a press on its own parts is over. So the next key acts
  in the app, and none in a hidden one.
- **Whoever comes to the bar by the keyboard stays there.** As a menu, a popover or a dialog closes that they
  opened from a part of the bar with a key, the focus is on that part again, or on the one that they went on to
  meanwhile. The app gets it straight away where they pressed something with the mouse or a finger meanwhile, if
  only to close what was open.
- **Once the part of the shell's that has the focus is gone, the app gets it**: the offer of the notifications as a
  key answers it, a gold badge whose button let the work go, the last toast as a key closes it. While another toast
  stands, the toasts' list has the focus, and Tab goes on to that toast. Over a screen of the shell's own nothing is
  given it, and Tab goes on from where the part stood.
- **While a menu, a popover or a dialog of the shell's is open, a clear layer lies over the frames**
  (`src/components/shell/clear-layer.tsx`). A press there closes what is open and does nothing in the app, and
  the next press acts again. What counts as open is whatever goes by
  [`useEscape`](../../../docs/pilot-ui.md#esc).
- **A press on the shell's own parts closes what is open in the app**, and does there what it does, one on a toast
  apart. The app sees to it by itself, by the parts of [`pilot-ui`](../../../docs/pilot-ui.md#the-page-around-a-frame),
  and the shell does nothing for it.
- **Esc and `?` work with the focus in a frame too** (`src/lib/keys.ts`). The shell acts on neither where the
  app used the key, so Esc closes what is open in the app first and then what is open in the shell, nor where a
  text field has the focus.
- **One press that writes is under way at a time in all of Pilot's page** (`src/lib/presses.ts`): while one
  waits in the shell or in an app, another does nothing in any of them. A write that no press made keeps no
  press waiting.

**The shell looks into an app's page for four things** (`src/lib/app-frames.ts`), and each further use is named
here, so that none spreads unseen. It listens and looks. It calls nothing of the app's and changes nothing in
its page:

- the Esc or the `?` that the app left;
- the words in the app's fields that a reload would take;
- whether a text field has the focus there, for that reload and for a phone's keyboard. A frame inside the app's
  that has the focus counts as one, and the shell looks no deeper;
- whether a page has come into the frame at all, for [how long it may take](#the-frames).

## The theme and the size

**Both are kept in the browser, in [the entry `pilot.shell`](#what-the-browser-keeps-for-the-shell)** of its local
storage (`src/lib/browser-state.ts`), and are [`pilot-ui`'s](../../../docs/pilot-ui.md#the-theme-and-the-size) to
set on the page. An app is told both before it draws anything and at each change, the system's theme too, as it is
to be drawn.

**Each page sets the size for itself.** The shell's zoom is on its own parts and not on its root
(`src/components/shell/shell.css`), or a frame would be sized twice. So a frame is as wide as the window in the
window's own pixels, and the app finds itself on a phone exactly where the shell does.

**The browser's own bar on a phone has the tint of the tab line** (D194), and off one the top bar's blue. The page's
head (`index.html`) has three `theme-color`s by their `media`, and the browser takes the first that holds. A theme
that the person chose over the system's gives both of a phone's that theme's tint (`src/lib/look.ts`).

## The installed app and the service worker

**Chrome installs Pilot by three things that never change their address**: the manifest (`public/manifest.json`), the
icons beside it, and the service worker at `/sw.js`, whose scope is all of Pilot's address. Another address of one of
them would lose the Pilots that are installed, and their notifications with them.

**The icons** are renders of one mark, the operator's control tower, modelled in `assets/icon/ATC-tower.blend`, whose
`README.txt` says how one is made. Each in `public/` is a copy of its render, and `tests/support/icons.test.ts` is
red where one isn't: `favicon.png` and the `icon-*.png` are the white tower on blue, `logo.png` the same tower in
blues on white, for the bars (D020), and `badge.png` its silhouette, for a phone's status bar.

**The worker** (`src/workers/service-worker.js`) is registered as the page starts, signed in or not
(`src/lib/service-worker.ts`). It caches nothing, and does these:

- **It answers a navigation to the shell that the network doesn't**, with one line, "Pilot is unreachable. Try again
  when you are back on the network." Under `/api/`, under `/ui/` and where an app stands outside the shell it leaves
  the browser to itself, so that an editor that can't be reached shows the browser's own error.
- **It has the sign-in renewed for what no page's code asks for**: a picture, or a tab of its own, of an app's
  internal API, `/api/<app>/ui/`, as an attachment. It asks again once the sign-in is renewed, and where that is over
  it leads the tab to the form and back, its query with it.
- **It shows a push, and leads to its address at a tap**
  ([`notifications.md`](../../projects/docs/notifications.md#the-service-worker)). It picks the page of the shell's
  that was used last, never a frame nor a tab outside the shell, and tells it the address. The page goes there as by
  a link, with nothing loaded anew, and says so. Where none says so within three seconds the worker loads the
  address in that page, and where no page is open it opens one.

**It names no app's address** (D427). The `outside` of the list is put before its text as it is served, by
`vite-service-worker.ts`, so a build and a dev server have that of their own list.

## A connection that is down or slow

**The whole page lies under a tint then, the frame and a dialog in it too**, which takes every press, with
"Connecting…" in its middle, or "Retrying…" once an attempt to open the stream has failed
(`src/components/shell/connection-tint.tsx`). It comes where the stream has been gone for more than three
seconds or isn't up three seconds after the start, where the browser is offline, and where a call has been under
way for more than eight seconds, one of the shell's own or [of the app in
view](frame-library.md#a-call-to-the-apps-own-backend). It lifts at once when the connection is back.

## A phone's keyboard

**The shell alone says whether it is up** (`src/lib/keyboard.ts`), since the window that shrinks for one is the
shell's. It is up where the window stands more than 150 px under the tallest it has stood at its width, and a
text field, of the shell's page or of the app in view, had the focus as it dropped or since. It counts as up
until the window grows back. The shell's tab line gives way to it, and each app is told, for a tab line of its
own.

## Reloads and versions

**A reload waits until it takes nothing from anybody** (`src/lib/reload-hold.ts`). Three things hold it back:

- words in a field of a page that it takes, but for a field marked `data-survives-reload`. Those in a frame
  inside an app's hold nothing back;
- something that such a page is saving, by a press or by none, which an app
  [says](frame-library.md#the-presses-the-saving-and-the-reload);
- the focus in a text field of any page, out of view too, unless the tab comes back into view at that moment.

While one is owed the shell looks at once, every second, and as the tab comes back into view.

- **An app's page is loaded again alone where the app asks for it**, as for a new version of its own. A new
  frame takes the old one's place, at the address and with the note that it had, and the browser's history has
  nothing more. The app asks once for each version: the shell knows none of an app's.
- **The whole page is loaded again for two things alone**: a newer version of the shell, and an app whose page
  speaks [another version](frame-library.md#the-words-and-their-version) than the shell does. The shell finds
  the first as its stream stands, each time, by comparing the commit that it was built from with `/version.json`
  of its page server. Such an app gets no answer meanwhile.
- **Each version has the page loaded again once.** The tab remembers for which it was, and where the page that
  came is no newer or still doesn't fit, as in the middle of a roll, it isn't loaded again for the same. The app
  then counts as one that doesn't answer, and is tried again at that pace.

The worker that holds the stream needs no such check, since [its address has its
version](channels.md#the-shells-stream).

## What the browser keeps for the shell

| Entry | In | What it is |
|---|---|---|
| `pilot.shell` | local storage | `theme` and `size`; `notificationsOffered`, whether [the offer](../../projects/docs/notifications.md#the-offer) was answered here; and `subscribedFor`, the handle of whoever this browser's push subscription is |
| `pilot.enter-sends` | local storage | [what Enter does in a chat](#what-enter-does-in-a-chat) |
| `pilot.shell.places` | the tab's session storage | [where the person was last](shell-address.md#a-press-on-an-entry) in each entry of the navigation, and the place before that |
| `pilot.shell.reloaded-for` | the tab's session storage | the versions for which the whole page was loaded again |

**The four fields of `pilot.shell` come over once from the entry `pilot`**, where today's app kept them
(`src/exceptions/before-the-shell.ts`), as the page first opens in a browser that has no `pilot.shell`. Beyond that the
shell reads nothing of what today's app keeps, `pilot` and `pilot.unsent`, and it writes nothing there.
