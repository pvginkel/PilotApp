/**
 * A row's buttons in the Environments popup (F177.4, F177.6, F177.8, F177.12): the button by state,
 * KubeCoder's icons and titles, shown under the pointer, on the keyboard's focus and always on a
 * phone; a Start waiting on KubeCoder's answer turning the row's icon to the grey loader with no
 * second Start offered, its mark going on when the popup closes, and Retry, which keeps its icon;
 * Stop and Kill, presses that write, Kill asking first in KubeCoder's words; the keyboard's focus
 * over a write; a press on an environment the fleet no longer holds, or on a verb its state no
 * longer offers, a toast with nothing sent. What a press writes on KubeCoder, its refusal and the
 * rows following the fleet live are tests/chats/popup-buttons.spec.ts's.
 */

import type { ComponentProps } from 'react';
import { expect, test, vi } from 'vitest';
import { page, userEvent, type Locator } from 'vitest/browser';
import type { Refusal } from '@/hooks/use-env-acts';
import { useStarts } from '@/hooks/use-env-starts';
import type { FleetEnvironment } from '@/lib/fleet';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { advance, stopClock } from 'pilot-ui/testing/clock';
import { envPopup, EnvsOn, openedPopup, type PopupFrame } from '@/testing/env-popup';
import { environment } from '@/testing/fleet';
import { held } from 'pilot-ui/testing/held';
import { newToasts } from '@/testing/mount';
import { own } from '@/testing/own';

type Status = FleetEnvironment['status'];
type Post = Parameters<typeof useStarts>[0]['post'];

/** A phone's zoom until a size is picked (pilot-ui's size.ts). */
const PHONE_ZOOM = 32 / 30;
const SPINNER = '.lucide-loader-circle';
const CAPPED = 'node example-node is at its environment limit';
const KILL_TEXT =
  "The pod is force-removed at zero grace to recover a stuck environment. The environment's storage, its address and its DNS name are kept, and it can be started again.";
/** A warning, which keeps a stopped environment on the default list. */
const OUTDATED: FleetEnvironment['issues'] = [{ severity: 'warning', title: 'Its worker is outdated', detail: null, time: null }];
/** Pilot's warnings on an act: none. */
const unwarned = () => Promise.resolve([]);
const UNANSWERED: Refusal = { reason: 'the controller does not answer', detail: null };

/** An environment at `status`, listed on the default list. */
const at = (id: string, status: Status) => environment(id, { status, issues: status === 'stopped' ? OUTDATED : [] });

const width = (locator: Locator) => boxOf(locator).width;

/** The keyboard's focus on a button. */
async function focusOn(button: Locator): Promise<void> {
  await userEvent.keyboard('{Shift}');
  (button.element() as HTMLElement).focus();
}

test('a row’s button by state, KubeCoder’s icons and titles', async () => {
  const slots: [Status, string[]][] = [
    ['running', ['stop']],
    ['stopped', ['start']],
    ['error', ['retry', 'kill']],
    ['provisioning', ['kill']],
    ['starting', ['kill']],
    ['stopping', ['kill']],
    ['deleting', []],
  ];
  const { env } = await envPopup({ environments: slots.map(([status]) => at(`lab-${status}`, status)) });
  for (const [status, verbs] of slots) {
    await expect.element(env(`lab-${status}`).row).toBeVisible();
    expect(env(`lab-${status}`).verbs(), status).toEqual(verbs);
  }

  // KubeCoder's codicons: play, debug-stop (a square smaller than Lucide's), debug-restart, circle-slash.
  const buttons: [string, string, string, string][] = [
    ['stop', 'lab-running', 'Stop Environment', 'path[d="M6 6h12v12H6z"]'],
    ['start', 'lab-stopped', 'Start Environment', '.lucide-play'],
    ['retry', 'lab-error', 'Retry Environment', '.lucide-rotate-cw'],
    ['kill', 'lab-error', 'Kill Environment', '.lucide-ban'],
  ];
  for (const [verb, id, title, icon] of buttons) {
    const button = env(id).button(verb);
    await expect.element(button).toHaveAttribute('title', title);
    await expect.element(button).toHaveAccessibleName(`${title}: ${id}`);
    expect(button.css(icon).elements(), verb).toHaveLength(1);
  }
});

test('shows its buttons under the pointer and on the keyboard’s focus, taking no room otherwise', async () => {
  const { env, part } = await envPopup({ environments: [environment('lab-1', { status: 'error', managed_by: 'pilot' })] });
  const { row, acts, badge, button } = env('lab-1');
  const end = () => Math.round(boxOf(row).right - boxOf(badge).right);

  // Hidden, they take no room: the "M" stands at the row's end.
  expect(width(acts)).toBe(0);
  expect(end()).toBe(4);

  // Under the pointer they show with the ⋯, the "M" moving left, at 24 px each.
  await row.hover();
  await expect.poll(() => width(acts)).toBe(24 + 2 + 24 + 2 + 24);
  expect(end()).toBe(4 + 24 + 2 + 24 + 2 + 24 + 2);
  await part('title').hover();
  await expect.poll(() => width(acts)).toBe(0);

  // The keyboard's focus on one shows them.
  await focusOn(button('retry'));
  await expect.poll(() => width(acts)).toBe(24 + 2 + 24 + 2 + 24);
});

test('on a phone its buttons show always, at 32 px each, with no ⋯', async () => {
  await page.viewport(390, 844);
  const { env } = await envPopup({ environments: [environment('lab-1', { status: 'error', managed_by: 'pilot' })] });
  await expect.element(env('lab-1').row).toBeVisible();
  expect(width(env('lab-1').acts)).toBeCloseTo((32 + 2 + 32) * PHONE_ZOOM, 1);
});

/** The node's cap refusing the environment's start, which stays as it was. */
const capped = (id: string) => ({ env_id: id, state: 'failed', reason: CAPPED, title: CAPPED, detail: null, status: null }) as const;

type Ends = Parameters<typeof useStarts>[0]['onEnds'];

/** A page that hears how starts end from the first, and hears of none. */
const hearsNone: Ends = (_heard, live) => {
  live();
  return () => undefined;
};

interface StartingProps extends ComponentProps<typeof EnvsOn> {
  post: Post;
  onEnds: Ends;
  streams: boolean;
}

/** The popup on the page's own starts, as its container holds them, `post` asking for one. */
function Starting({ post, onEnds, streams, ...given }: StartingProps) {
  const starts = useStarts({ post, onEnds, streams: () => streams });
  return <EnvsOn {...given} starts={starts} />;
}

/** The popup on one environment, whose start `post` answers and ends as `onEnds` tells, on a stream that `streams` or not, by its row's parts. */
async function startable(first: FleetEnvironment, post: Post, onEnds = hearsNone, streams = true) {
  const toasts = newToasts();
  const on = (now: FleetEnvironment) => (frame: PopupFrame) => <Starting environments={[now]} post={post} onEnds={onEnds} streams={streams} {...frame} />;
  const { env, opener, root, redrawWith } = await openedPopup(on(first), { toasts });
  return { ...env(first.env_id), opener, root, toasts, redraw: (now: FleetEnvironment) => redrawWith(on(now)) };
}

test('a Start waits on KubeCoder’s answer: the row’s icon the loader in grey, turning under reduced motion too, no second Start, its mark going on when the popup closes', async () => {
  const id = own('lab');
  const answer = held();
  const post = vi.fn<Post>(() => answer.promise.then(() => capped(id)));
  const { row, state, button, verbs, opener, root, toasts } = await startable(at(id, 'stopped'), post);
  await expect.element(state).toHaveAttribute('data-icon', 'vm-outline');

  await row.hover();
  await button('start').click();
  await expect.element(state).toHaveAttribute('data-icon', 'loading~spin');
  await expect.element(state).toHaveClass('grey');
  expect(getComputedStyle(state.element()).animationName).toBe('spin');
  expect(verbs()).toEqual([]);

  await userEvent.keyboard('{Escape}');
  await expect.element(root).not.toBeInTheDocument();
  await opener.click();
  await expect.element(state).toHaveAttribute('data-icon', 'loading~spin');
  expect(verbs()).toEqual([]);

  // Refused: a toast in KubeCoder's words, and Start offered again.
  answer.resolve();
  await expect.element(state).toHaveAttribute('data-icon', 'vm-outline');
  expect(verbs()).toEqual(['start']);
  expect(toasts.showError.mock.calls).toEqual([[`Could not start ${id} — ${CAPPED}`]]);
  expect(post.mock.calls).toEqual([[id]]);
});

test('a Start that waits ends by what the stream tells, of this environment alone, before the answer or after it, and is asked for again as a stream that broke is back', async () => {
  const id = own('lab');
  const waits = { env_id: id, state: 'waiting', reason: null, title: null, detail: null, status: null } as const;
  const post = vi.fn<Post>(() => Promise.resolve(waits));
  let told!: Parameters<Ends>;
  const ended = vi.fn();
  const onEnds: Ends = (...listeners) => {
    told = listeners;
    return ended;
  };
  const { state, row, button, toasts } = await startable(at(id, 'stopped'), post, onEnds);

  await row.hover();
  await button('start').click();
  // Nothing is asked before the page would hear how it ends.
  await expect.element(state).toHaveAttribute('data-icon', 'loading~spin');
  expect(post).not.toHaveBeenCalled();
  const [heard, live] = told;
  live();
  await expect.poll(() => post.mock.calls).toEqual([[id]]);
  heard({ ...capped(id), env_id: own('other') });
  await expect.element(state).toHaveAttribute('data-icon', 'loading~spin');

  // The stream is back after it broke.
  live();
  await expect.poll(() => post.mock.calls).toEqual([[id], [id]]);
  heard(capped(id));
  await expect.element(state).toHaveAttribute('data-icon', 'vm-outline');
  expect(toasts.showError.mock.calls).toEqual([[`Could not start ${id} — ${CAPPED}`]]);
  expect(ended).toHaveBeenCalledTimes(1);
});

test('a Start pressed while the stream is broken is asked for at once', async () => {
  const id = own('lab');
  const post = vi.fn<Post>(() => Promise.resolve(capped(id)));
  const { row, button, toasts } = await startable(at(id, 'stopped'), post, () => () => undefined, false);
  await row.hover();
  await button('start').click();
  await expect.poll(() => toasts.showError.mock.calls).toEqual([[`Could not start ${id} — ${CAPPED}`]]);
  expect(post.mock.calls).toEqual([[id]]);
});

test('a Retry waiting on KubeCoder’s answer keeps the error’s icon and Retry offered, as KubeCoder’s list marks Start alone', async () => {
  const id = own('lab');
  const answer = held();
  const post = vi.fn<Post>(() => answer.promise.then(() => capped(id)));
  const { row, state, button, verbs, toasts } = await startable(at(id, 'error'), post);

  await row.hover();
  await button('retry').click();
  expect(post.mock.calls).toEqual([[id]]);
  await expect.element(state).toHaveAttribute('data-icon', 'error');
  expect(verbs()).toEqual(['retry', 'kill']);

  answer.resolve();
  await expect.poll(() => toasts.showError.mock.calls).toEqual([[`Could not retry ${id} — ${CAPPED}`]]);
  await expect.element(state).toHaveAttribute('data-icon', 'error');
});

test('Retry on one in error starts it again, as Start does', async () => {
  const id = own('lab');
  const post = vi.fn<Post>(() => Promise.resolve({ env_id: id, state: 'accepted', reason: null, title: null, detail: null, status: null }));
  const { row, state, button, verbs, toasts, redraw } = await startable(at(id, 'error'), post);

  await row.hover();
  await button('retry').click();
  expect(post.mock.calls).toEqual([[id]]);
  await redraw(environment(id));
  await expect.element(state).toHaveAttribute('data-icon', 'vm-running');
  expect(verbs()).toEqual(['stop']);
  expect(toasts.showError).not.toHaveBeenCalled();
});

test('Stop is a press that writes: disabled at once, the spinner after a third of a second, until the controller answers; refused, a toast in KubeCoder’s words and the focus back on it', async () => {
  stopClock();
  const [read, write] = [held(), held()];
  const send = vi.fn(() => write.promise.then(() => UNANSWERED));
  const toasts = newToasts();
  const lab = environment('lab-1');
  const { env } = await envPopup({ environments: [lab], acts: { warnings: () => read.promise.then(() => []), send } }, { toasts });
  const stop = env('lab-1').button('stop');

  await focusOn(stop);
  await userEvent.keyboard('{Enter}');
  await expect.element(stop).toBeDisabled();
  await advance(332);
  // So that a quick write never flashes one.
  expect(stop.css(SPINNER).query()).toBeNull();
  await advance(1);
  await expect.element(stop.css(SPINNER)).toBeVisible();

  // Pilot's warnings read, none, the same press writes.
  read.resolve();
  await expect.poll(() => send.mock.calls).toEqual([['stop', lab]]);
  await expect.element(stop).toBeDisabled();
  await expect.element(stop.css(SPINNER)).toBeVisible();
  expect(toasts.showError).not.toHaveBeenCalled();

  write.resolve();
  await expect.element(stop).toBeEnabled();
  expect(toasts.showError.mock.calls).toEqual([['Could not stop lab-1 — the controller does not answer']]);
  await expect.element(stop.css(SPINNER)).not.toBeInTheDocument();
  await expect.element(stop).toHaveFocus();
  expect(send).toHaveBeenCalledTimes(1);
});

test.each(['the fleet’s change', 'the controller’s answer'])('Stop stops it, the focus going on to the row’s button, %s the first to come', async (first) => {
  const write = held();
  const send = vi.fn(() => write.promise.then(() => null));
  const [other, lab] = [environment('lab-1'), environment('lab-2')];
  const { env, redraw } = await envPopup({ environments: [other, lab], acts: { warnings: unwarned, send } });
  const { state, button, verbs } = env('lab-2');
  const [stop, start] = [button('stop'), button('start')];
  const moves = () => redraw({ environments: [other, at('lab-2', 'stopped')] });

  await focusOn(stop);
  await userEvent.keyboard('{Enter}');
  await expect.poll(() => send.mock.calls).toEqual([['stop', lab]]);
  if (first === 'the fleet’s change') {
    await moves();
    await expect.element(start).toBeInTheDocument();
    write.resolve();
  } else {
    write.resolve();
    await expect.element(stop).toBeEnabled();
    await moves();
  }
  await expect.element(state).toHaveAttribute('data-icon', 'vm-outline');
  expect(verbs()).toEqual(['start']);
  await expect.element(start).toHaveFocus();
  expect(send).toHaveBeenCalledTimes(1);
});

test('Kill asks first, KubeCoder’s question in the danger’s colour; Cancel sends nothing, its act kills', async () => {
  const send = vi.fn(() => Promise.resolve(null));
  const lab = at('lab-1', 'starting');
  const { env, question, root } = await envPopup({ environments: [lab], acts: { warnings: unwarned, send } });
  const { row, acts, button } = env('lab-1');
  const [kill, ask] = [button('kill'), question('env.kill')];

  await row.hover();
  await kill.click();
  await expect.element(ask.root).toHaveAttribute('role', 'dialog');
  await expect.element(ask.head).toHaveTextContent('Kill lab-1?');
  expect(textsOf(ask.lines)).toEqual([KILL_TEXT]);
  await expect.element(ask.yes).toHaveTextContent('Kill');
  await expect.element(ask.yes).toHaveClass('btn-danger');
  await expect.element(ask.yes).toHaveAttribute('title', 'Kill lab-1');
  await expect.element(ask.cancel).toHaveFocus();
  await expect.element(kill).toHaveClass('asking');
  expect(width(acts)).toBeGreaterThan(0);
  // The popup stays open under its question, and words wider than its buttons stay within 400 px.
  expect(width(ask.root)).toBeLessThanOrEqual(400);

  await ask.cancel.click();
  await expect.element(ask.root).not.toBeInTheDocument();
  await expect.element(kill).toHaveFocus();
  expect(send).not.toHaveBeenCalled();

  await row.hover();
  await kill.click();
  await ask.yes.click();
  await expect.element(ask.root).not.toBeInTheDocument();
  expect(send.mock.calls).toEqual([['kill', lab]]);
  await expect.element(root).toBeVisible();
});

test('a press on an environment the fleet no longer holds, or on a verb its state no longer offers, toasts and sends nothing', async () => {
  // The fleet the browser holds has moved on, its rows not drawn again yet.
  let fleet = [at('lab-1', 'stopped')];
  const toasts = newToasts();
  const { env, redraw } = await envPopup({ environments: [environment('lab-1')], acts: { fleetNow: () => ({ read: true, environments: fleet }) } }, { toasts });
  const { row, button, verbs } = env('lab-1');

  await row.hover();
  await button('stop').click();
  expect(toasts.showError.mock.calls).toEqual([['lab-1 is stopped now — Stop is no longer offered on it.']]);
  await redraw({ environments: fleet });
  expect(verbs()).toEqual(['start']);

  fleet = [];
  await row.hover();
  await button('start').click();
  expect(toasts.showError.mock.calls.slice(1)).toEqual([['lab-1 is no longer in the fleet.']]);
  await redraw({ environments: fleet });
  await expect.element(row).not.toBeInTheDocument();
});
