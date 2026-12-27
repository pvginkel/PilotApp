/**
 * An item open on its timeline, whole: its head, what it asks and its block's controls, by their
 * parts, its writes the test's own calls. The timeline stands as high as the window and scrolls in
 * it, as the app's does.
 */

import type { ComponentProps } from 'react';
import type { Locator } from 'vitest/browser';
import type { TimelineItem } from '@/hooks/use-timeline';
import type { TimelineWrites } from '@/hooks/use-timeline-writes';
import { drawn } from '@/testing/item-line';
import { mount } from '@/testing/mount';
import { OnTimeline } from '@/testing/on-timeline';

/** A block's controls by their parts, `root` its box. */
export function blockIn(root: Locator) {
  const part = (name: string) => root.getByTestId(`timeline.block.${name}`);
  return {
    root,
    head: part('head'),
    /** The head's kind, which a document's block has and an answered one-ask item's. */
    kind: part('kind'),
    toggle: part('toggle'),
    answered: part('answered'),
    who: part('who'),
    time: part('time'),
    options: part('option'),
    /** The option, or an action's, whose own words start with `label`. */
    option: (label: string) => part('option').filter({ hasText: new RegExp(`^${label}`) }),
    acts: part('act'),
    act: (label: string) => part('act').filter({ hasText: label }),
    other: part('other'),
    /** Other's console, which stands in its row's place while it is open. */
    console: part('console'),
    consoleField: part('console.field'),
    consoleSend: part('console.send'),
    consoleCancel: part('console.cancel'),
    paste: part('paste'),
    done: part('done'),
    field: part('field'),
    noteField: part('note-field'),
    /** The block's own Send, a question's and a one-ask item's. */
    send: part('send'),
    said: part('said'),
    note: part('note'),
    deferred: part('deferred'),
    yes: root.getByTestId('timeline.confirm.yes'),
    no: root.getByTestId('timeline.confirm.no'),
    /** A No's console, for its reason. */
    reason: root.getByTestId('timeline.confirm.console.field'),
    reasonCancel: root.getByTestId('timeline.confirm.console.cancel'),
  };
}

interface Around extends Omit<ComponentProps<typeof OnTimeline>, 'children'> {
  writes?: TimelineWrites;
}

/** The item on its timeline by its parts, redrawn as the next read has it. */
export async function boxOfItem(which: TimelineItem, { writes, ...timeline }: Around = {}, mounted?: Parameters<typeof mount>[1]) {
  const on = (next: TimelineItem) => (
    <div className="flex h-window flex-col">
      <OnTimeline {...timeline}>{drawn(next, { writes })}</OnTimeline>
    </div>
  );
  const screen = await mount(on(which), mounted);
  const root = screen.getByTestId('timeline.item');
  return {
    screen,
    root,
    redraw: (next: TimelineItem) => screen.rerender(on(next)),
    head: root.getByTestId('timeline.item.head'),
    kind: root.getByTestId('timeline.item.kind'),
    title: root.getByTestId('timeline.item.title'),
    text: root.getByTestId('timeline.item.text'),
    read: root.getByTestId('timeline.item.read'),
    block: blockIn(root.getByTestId('timeline.block')),
  };
}
