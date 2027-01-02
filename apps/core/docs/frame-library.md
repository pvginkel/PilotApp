# pilot-core-frame, an app in the shell's frame

What an app's page has of [the shell](shell.md) around it, and what it says to it. It is the TypeScript library
`pilot-core-frame`, in `apps/core/libs/frame`, a library of Core's, with the component `core-libs:frame`. The
two speak over Penpal and over nothing else, and the shell takes the shapes of what they say from here too
(D431, D453, D475).

Three pages take it: the shell, today's app (`apps/projects/frontend/src/main.tsx`, [its page on the
frame](../../projects/docs/ui.md#the-shell-around-the-app)), and the tests' [tiny app](shell-tests.md#the-tiny-app),
`apps/core/frontend/tests/tiny-app/`, which is a whole small example of an app under the shell.

On this page a path that begins with `src/` counts from the library's folder.

## Taking it

**An app takes it as [any library](../../../docs/pilot-ui.md#taking-the-library)**, by its name with the path to
it in its `package.json`, `"pilot-core-frame": "file:../../core/libs/frame"`. It has `core` on its line in
`apps/dependencies.toml`, and its image copies the library too. TanStack's router is a peer, the app's own, and
`penpal` comes along. The library draws nothing and has no stylesheet.

**The app is in [the shell's list](shell.md#the-list-of-the-apps)**, and its page is served at the `page` that
stands there, with its assets under it.

## Connecting

An app connects as its page starts, and draws nothing before it has the answer:

```tsx
const frame = await connectToShell({ address: '/harbour', page: '/ui/harbour' }, ({ theme, size, presses, dialogOpen }) => {
  startTheme(theme);
  startSize(size);
  sharePresses(presses);
  shareDialogs(dialogOpen);
  return { title: 'Harbour', homeBar: true };
});
const router = createRouter({ routeTree, history: frame.history });
createRoot(document.getElementById('root')!).render(<RouterProvider router={router} />);
```

- **The two routes** are those of the app's entry in the list: what its addresses in the address bar begin with,
  and where its own page is. Its router has the first, and its assets the second.
- **The second argument, `begin`, runs as the shell has answered and before anybody sees the page.** There the
  app sets the theme and the size on its page, by
  [`pilot-ui`'s](../../../docs/pilot-ui.md#the-theme-and-the-size), and says what it [wants of the
  shell](#the-shells-page) from the first moment on. An app that sets them later is seen in the wrong ones for a
  moment. It also shares its presses and its dialogs there with [the page
  around](../../../docs/pilot-ui.md#the-page-around-a-frame).
- **The shell shows the page once `begin` is through.** It gives a page five seconds for all of that, and then
  says that the app doesn't answer. One that has come and whose files are still on their way has longer ([the
  frames](shell.md#the-frames)).
- **A page that somebody opened by itself leads the browser to the same address under the shell**, and the
  promise never settles. So the app's page server gives the page at its own address and nowhere else: one that
  answered with it at the address under the shell too would have it load itself without an end. Nor does the promise
  settle where the two [don't fit each other](#the-words-and-their-version).
- **A unit test's page is in a frame too, and has no shell**, so a module that connected as it loads would wait there
  without an end. An app connects in its `main.tsx` alone, and hands what it has of the frame to whoever needs it.
- **A page that opens out of view can't take the focus**, in a field that has it from the start either: the
  library has its root `inert` until it is shown for the first time. An app gives it then, as today's does
  (`src/lib/first-focus.ts` of its frontend).

## What the app has

`connectToShell()` answers with a `Frame` (`src/connect.ts`). What can change is a `Told`, with `read()` and
`onChange(listener)`, which fits `useSyncExternalStore` and is what `pilot-ui` calls a `Setting`. Each has its
first value as the app connects.

| Of it | What it is |
|---|---|
| `history` | [the history](#the-history) for the app's router |
| `arrival()` | [how the person came](shell-address.md#the-moves) to the entry that the history is at |
| `loadedAt` | the index of the entry at which the shell's page was loaded. An entry under it is an earlier page's |
| `onEntry(wayTo)` | says where [a press on an entry](shell-address.md#a-press-on-an-entry) of the app's leads, `{ href, note, adds }` or `'back'`, or nothing, which leaves it to the shell. Returns its removal |
| `shown` | whether the frame is in view. A hidden app marks nothing as seen. One that is shown has its backend take [its badge](what-stands.md#a-badge) away, which nobody else does |
| `person` | who is signed in, as [`people/self`](people.md#a-persons-calls) has them, so that an app asks Core for nothing |
| `theme`, `size` | how the page is to look: the theme as it is drawn, `light` or `dark`, and the step that the person picked, `null` for none |
| `want()`, `dialogOpen()`, `toast()`, `dropToast()` | [the shell's page](#the-shells-page) |
| `listen()`, `stream` | [the events](#the-events) |
| `send()`, `timed()` | [a call to the app's own backend](#a-call-to-the-apps-own-backend) |
| `presses`, `saving()`, `reload()` | [the presses, the saving and the reload](#the-presses-the-saving-and-the-reload) |
| `keyboardUp` | whether a phone's keyboard is up, for the `keyboardUp` of a [tab line](../../../docs/pilot-ui.md#the-tab-line) of the app's own. An app can't tell by itself |

### The history

- **The address is the shell's**, `/harbour/ships/7`, so a link opens the shell in a new tab.
- **The router has a move at once, and the address bar a message later.** Where the shell drops one, as the
  person has gone on, the app hears its new place.
- **The state that the router gives an entry is the entry's
  [note](shell-address.md#an-entry-of-the-browsers-history)**, without the router's own fields. What a link from
  elsewhere leads to has an empty one.
- **A link to an address that isn't the app's needs nothing more**: `history.push()` and a `Link` lead there, to
  another app's page or to the shell's own, and the app's router stays where it is.
- **A step back leaves the router where it is** until the shell says where it came to.
- **`useBlocker` does nothing** on this history.

### The shell's page

**`want({ title, navigation, homeBar })`** says what the app wants of [the shell's
page](shell.md#what-an-app-has-of-the-shells-page) while it is in view. What it leaves out stays as it was said
before, and what it gives as `undefined` is the shell's again. The last two count on a phone alone, so an app
needn't look whether it is on one. All that changed in one go reaches the shell at once.

**`dialogOpen(pressedBeside)`** says that a modal dialog of the app's is open, and returns its end. The shell
dims its own page meanwhile. `pressedBeside` is called at a press there, and does what a press beside the dialog
does. Of several that are open the last hears of it. An app whose dialogs are `pilot-ui`'s calls it nowhere: it hands
it to [`shareDialogs()`](../../../docs/pilot-ui.md#the-page-around-a-frame).

**`toast({ name, kind, words, detail, lasts })`** raises a toast, which the shell draws, in view or not. With a
`name` it takes the place of the app's last one of that name, and `dropToast(name)` takes it away. `detail` is
an error's, as words to copy.

### The events

**`listen(channel, hear)` has the events of one of [Core's channels](channels.md#a-channel)**, in view or not,
and answers `{ ready, stop }`. Once `ready` settles Core has the channel, and the app reads its data then, so
that it misses no change. An event comes with its `channel`, its `name` and its `data`. Several parts of an app
can listen to one channel, which the library asks for once.

**`stream` says whether the page's stream stands.** What came while it was broken is lost, so an app reads its
data again each time it is back. **The stream can be back before the app's own server answers**: Core ends it as the
app's backend opens its web socket, which after a roll is ahead of the first call that gets through. So an app asks
until it has an answer, for its data as for [its own version](#the-presses-the-saving-and-the-reload).

### A call to the app's own backend

**`send(request)` is the fetch for an app's calls.** One that is answered `401`, since the sign-in ran out
meanwhile, waits until the shell [has renewed it](sign-in.md#the-shell-and-its-sign-in) and is sent once more,
its body with it. All that wait at that moment wait for the same renewal. A second `401` is the call's answer,
and so is the first where the sign-in is over. A `503` with the code `SIGN_IN_UNAVAILABLE`, by a backend that
can't check a sign-in yet, is asked again after 1, 2, 4 and then every 5 seconds.

**`timed(answer)` is for each call that says how fast the connection is**, and hands its answer on. Where one
waits for longer than eight seconds while the app is in view, the shell [shows
it](shell.md#a-connection-that-is-down-or-slow). A call that takes its time by design isn't timed.
`timed(send(request))` has the wait for a renewal count with the call's.

### The presses, the saving and the reload

- **`presses` is for `sharePresses()` of `pilot-ui`**, by which the app's [presses that
  write](../../../docs/pilot-ui.md#the-press-that-writes) are one at a time with those of the shell and the
  other apps. An app says it once, in `begin`, and `usePress()` does the rest.
- **`saving(underWay)` says whether a write of the app's is under way**, by a press or by none, each time that
  this changes. It holds back [a reload](shell.md#reloads-and-versions) that would take the page, and no press.
- **`reload()` has the app's page loaded again**, once that takes nothing from the person. An app watches its
  own version and asks once for each new one, or it would be loaded again and again.
- **Nothing holds back a page that loads itself again**, by `location.reload()`. The shell [hides
  it](shell.md#the-frames) until it has connected again, at its place, and its `arrival()` says there what it
  said before.

## The words and their version

**What the two sides say stands in `src/words.ts` and nowhere else**: `ShellWords`, what the shell takes of a
frame, and `FrameWords`, what a frame takes of the shell. What a frame needs to draw is in the answer to its
first word, `Welcome`.

**`VERSION` is that of all of it.** A frame names its own as it connects. A change that an older side would take
wrongly has the next version, and so has a new word of the shell's, since a page that lacks a word that the
shell says to it is an error in the shell. A frame of another version gets no answer, and [the whole page is
loaded again](shell.md#reloads-and-versions). The first word itself, `connect(version)`, never changes, since an
old side has to be able to say it to a new one.

**A new word is built with both its ends**, here and in `apps/core/frontend/src/components/shell/app-frame.tsx`,
and the tiny app uses it.

**A change of the library** runs its own tests at a phase's gate, by the component `core-libs:frame`
([`suites.md`](../../../docs/suites.md#the-gate)), and in the build those and every suite and image of the apps
that use it ([`deployment.md`](../../../docs/deployment.md#the-parts-a-build-runs)).

## Its suite

```bash
kc project test --project core-libs:frame
cexec modern-app sh -c 'cd apps/core/libs/frame && pnpm test:unit src/history.test.ts'   # a targeted check
```

It is Vitest's, as [`pilot-ui`'s](../../../docs/pilot-ui.md#its-suite), on one worker and with no lock: in Node,
and in a headless Chromium what a router makes of the history. There is no shell in it. A test holds the other
end of the words as functions of its own, and [Core's browser suite](shell-tests.md#the-browser-suite) has the
two together.
