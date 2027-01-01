/**
 * A frame's connection, over Penpal on the two ports of a channel. At the other end are functions of the test's
 * own, and no shell.
 */

import { connect, PortMessenger } from 'penpal';
import { expect, test, vi, type TestContext } from 'vitest';
import { advance, stopClock } from 'pilot-ui/testing/clock';
import { place } from '../tests/place';
import { person, welcome } from '../tests/welcome';
import { connectOver, type Frame } from './connect';
import { VERSION, type AllWants, type ChannelEvent, type FrameWords, type Move, type ShellWords, type Wants } from './words';

/** A frame that connects to the functions of `answers`, and does `begin` once it is answered. */
function connected({ onTestFinished }: TestContext, answers: Partial<ShellWords> = {}, begin?: (frame: Frame) => Wants) {
  const { port1, port2 } = new MessageChannel();
  const methods = { connect: () => welcome(), want: () => {}, ...answers };
  const other = connect<FrameWords>({ messenger: new PortMessenger({ port: port1 }), methods });
  const frame = connectOver(new PortMessenger({ port: port2 }), '/harbour', begin);
  onTestFinished(async () => {
    await frame;
    // Behind all that the frame has said, which has its answers by then.
    await (await other.promise).pressedBeside();
    other.destroy();
  });
  return { frame, other: other.promise };
}

test('A frame says its version as it connects, and begins at the place of the answer', async (context) => {
  const answer = vi.fn(() => welcome({ place: place({ arrival: 'reloaded' }) }));

  const { history, arrival, loadedAt, shown } = await connected(context, { connect: answer }).frame;

  expect(answer.mock.calls).toEqual([[VERSION]]);
  expect(history.location.href).toBe('/harbour/ships');
  expect(arrival()).toBe('reloaded');
  expect(loadedAt).toBe(7);
  expect(shown.read()).toBe(true);
});

test('A frame begins at the newest place, where the shell moved on while it answered', async (context) => {
  const { frame, other } = connected(context, {
    // The answer is made first and comes last.
    connect: async () => {
      await (await other).goTo(place({ move: 5, href: '/harbour/ships/9', key: 'nine', index: 8, arrival: 'moved' }));
      return welcome();
    },
  });

  const { history, arrival } = await frame;

  expect(history.location.href).toBe('/harbour/ships/9');
  expect(arrival()).toBe('moved');
});

test('A frame hears that it is hidden and shown, and that it was hidden while the shell answered', async (context) => {
  const { frame, other } = connected(context, {
    connect: async () => {
      await (await other).show(false);
      return welcome();
    },
  });
  const { shown } = await frame;
  expect(shown.read()).toBe(false);

  const heard: boolean[] = [];
  shown.onChange(() => heard.push(shown.read()));
  await (await other).show(true);
  await (await other).show(false);
  expect(heard).toEqual([true, false]);
});

test('Moves arrive in the order they were made, and a note of 200 kB goes over whole and comes back whole', async (context) => {
  const log = Array.from({ length: 5_000 }, (_, line) => `Line ${line} of the log, invented — ünïcode too`);
  const moves: Move[] = [];
  const { frame, other } = connected(context, {
    move: (move) => void moves.push(move),
  });
  const { history } = await frame;

  history.replace('/harbour', {});
  history.push('/harbour/ships/7', { log });
  history.push('/harbour/ships/9', {});

  await expect.poll(() => moves.map(({ href }) => href)).toEqual(['/harbour', '/harbour/ships/7', '/harbour/ships/9']);
  const { href, note, key } = moves[1];
  expect(JSON.stringify(note).length).toBeGreaterThan(200_000);
  expect(note).toEqual({ log });

  await (await other).goTo({ move: 5, href, note, key, index: 8, arrival: 'returned' });

  expect(history.location.state).toEqual({ log, key, __TSR_key: key, __TSR_index: 8 });
});

test('The app says where a press on an entry of its own leads, for as long as it wants to, and before that nothing', async (context) => {
  const { frame, other } = connected(context);
  const { onEntry } = await frame;
  const { wayTo } = await other;
  expect(await wayTo('/harbour/ships')).toBeUndefined();

  const list = { href: '/harbour/ships', note: { overHome: true }, adds: true };
  const stop = onEntry((entry) => (entry === '/harbour' ? 'back' : list));
  expect([await wayTo('/harbour/ships'), await wayTo('/harbour')]).toEqual([list, 'back']);

  stop();
  expect(await wayTo('/harbour')).toBeUndefined();
});

test('A frame hears that the stream broke and is back, and that it broke while the shell answered', async (context) => {
  const { frame, other } = connected(context, {
    connect: async () => {
      await (await other).stream(false);
      return welcome();
    },
  });
  const { stream } = await frame;
  expect(stream.read()).toBe(false);

  const heard: boolean[] = [];
  stream.onChange(() => heard.push(stream.read()));
  await (await other).stream(true);
  await (await other).stream(false);
  expect(heard).toEqual([true, false]);
});

test('A frame has who is signed in, the theme and the size in the answer, and hears each change, one that came before the answer too', async (context) => {
  const { frame, other } = connected(context, {
    connect: async () => {
      await (await other).look({ theme: 'dark', size: 4 });
      await (await other).person(person({ alarms: false }));
      return welcome({ look: { theme: 'light', size: 0 } });
    },
  });
  const { person: self, theme, size } = await frame;
  expect([self.read(), theme.read(), size.read()]).toEqual([person({ alarms: false }), 'dark', 4]);

  const heard: unknown[] = [];
  for (const each of [self, theme, size]) each.onChange(() => heard.push(each.read()));
  const { look, person: say } = await other;
  await look({ theme: 'light', size: 4 });
  await look({ theme: 'light', size: null });
  await say(person({ name: 'Ada of the Harbour' }));
  expect(heard).toEqual(['light', null, person({ name: 'Ada of the Harbour' })]);
});

test('An app begins on what the shell answered, and what it wants from there is the first that the shell hears', async (context) => {
  const said: unknown[] = [];
  const { frame, other } = connected(
    context,
    {
      connect: async () => {
        await (await other).goTo(place({ move: 5, href: '/harbour/ships/9', key: 'nine', index: 8, arrival: 'moved' }));
        await (await other).look({ theme: 'dark', size: 4 });
        return welcome();
      },
      want: (wants) => void said.push(wants),
      toast: (toast) => void said.push(toast),
    },
    ({ theme, size, history }) => ({ title: `${theme.read()} at ${size.read()}`, navigation: history.location.pathname !== '/harbour/ships/9' }),
  );
  const { want, toast } = await frame;
  toast({ kind: 'info', words: 'Ship ahoy' });
  await vi.waitFor(() => expect(said).toHaveLength(2));
  want({ navigation: true });
  await vi.waitFor(() => expect(said).toHaveLength(3));
  expect(said).toEqual([
    { title: 'dark at 4', navigation: false, dialog: false },
    { kind: 'info', words: 'Ship ahoy' },
    { title: 'dark at 4', navigation: true, dialog: false },
  ]);
});

test('An app that wants nothing says so too', async (context) => {
  const want = vi.fn<(wants: AllWants) => void>();
  await connected(context, { want }).frame;
  await vi.waitFor(() => expect(want.mock.calls).toEqual([[{ dialog: false }]]));
});

test('A press beside an app’s dialog reaches the dialog', async (context) => {
  const { frame, other } = connected(context);
  const { dialogOpen } = await frame;
  const pressed = vi.fn();
  dialogOpen(pressed);
  await (await other).pressedBeside();
  expect(pressed).toHaveBeenCalledOnce();
});

test('An app says that a press of its own is under way, and hears of one elsewhere, one that began before the answer too', async (context) => {
  const press = vi.fn();
  const { frame, other } = connected(context, {
    press,
    connect: async () => {
      await (await other).press(true);
      return welcome();
    },
  });
  const { presses } = await frame;
  expect(presses.elsewhere()).toBe(true);
  await (await other).press(false);
  expect(presses.elsewhere()).toBe(false);

  presses.tell(true);
  presses.tell(false);
  await vi.waitFor(() => expect(press.mock.calls).toEqual([[true], [false]]));
});

test('An app says that it is saving something and that it no longer is, and asks to be loaded again', async (context) => {
  const said: unknown[] = [];
  const { frame } = connected(context, { saving: (underWay) => void said.push(underWay), reload: () => void said.push('reload') });
  const { saving, reload } = await frame;
  saving(true);
  saving(false);
  reload();
  await vi.waitFor(() => expect(said).toEqual([true, false, 'reload']));
});

test('A frame hears whether a phone’s keyboard is up, one that came up before the answer too', async (context) => {
  const { frame, other } = connected(context, {
    connect: async () => {
      await (await other).keyboard(true);
      return welcome();
    },
  });
  const { keyboardUp } = await frame;
  expect(keyboardUp.read()).toBe(true);

  const heard: boolean[] = [];
  keyboardUp.onChange(() => heard.push(keyboardUp.read()));
  await (await other).keyboard(false);
  await (await other).keyboard(true);
  expect(heard).toEqual([false, true]);
});

test('A toast goes over with all that it has, and its name to take it away', async (context) => {
  const [toast, dropToast] = [vi.fn(), vi.fn()];
  const { frame } = connected(context, { toast, dropToast });
  const page = await frame;
  const failed = { name: 'saving', kind: 'error', words: 'Not saved', detail: 'HTTP 500', lasts: 3000 } as const;
  page.toast(failed);
  page.dropToast('saving');
  await vi.waitFor(() => expect(dropToast.mock.calls).toEqual([['saving']]));
  expect(toast.mock.calls).toEqual([[failed]]);
});

test('A frame asks the shell for a channel, is ready once that answers, and hears its events until it stops', async (context) => {
  const said: string[] = [];
  let have!: () => void;
  const { frame, other } = connected(context, {
    listen: (channel) => {
      said.push(`listen ${channel}`);
      return new Promise((resolve) => (have = resolve));
    },
    unlisten: (channel) => void said.push(`unlisten ${channel}`),
  });
  const { listen } = await frame;
  const events: ChannelEvent[] = [];
  const ready = vi.fn();
  const { ready: there, stop } = listen('harbour/log', (event) => events.push(event));
  void there.then(ready);
  await expect.poll(() => said).toEqual(['listen harbour/log']);

  // One that comes before the answer is heard too.
  const { hear } = await other;
  await hear({ channel: 'harbour/log', name: 'log_grew', data: { up_to: 1 } });
  expect(events).toEqual([{ channel: 'harbour/log', name: 'log_grew', data: { up_to: 1 } }]);
  expect(ready).not.toHaveBeenCalled();
  have();
  await there;

  stop();
  await expect.poll(() => said).toEqual(['listen harbour/log', 'unlisten harbour/log']);
  await hear({ channel: 'harbour/log', name: 'log_grew', data: { up_to: 2 } });
  expect(events).toHaveLength(1);
});

test('A frame tells the shell of a call that takes too long, and that none does any more', async (context) => {
  stopClock('2026-05-04T10:00:00Z', { performance: true });
  const slow = vi.fn();
  const { frame } = connected(context, { slow });
  const { timed } = await frame;
  let answer!: () => void;
  const answered = timed(new Promise<void>((resolve) => (answer = resolve)));
  await advance(8000);
  answer();
  await answered;
  await vi.waitFor(() => expect(slow.mock.calls).toEqual([[true], [false]]));
});
