/** An item drawn on its timeline, with the parts of its line; and two done items, a decision's and a work item's. */

import type { ComponentProps } from 'react';
import { Item } from '@/components/timeline/item';
import type { TimelineItem } from '@/hooks/use-timeline';
import { mount } from '@/testing/mount';
import { ADA, OnTimeline } from '@/testing/on-timeline';
import { block, done, item, work } from '@/testing/timeline';
import { writes } from '@/testing/writes';

/** A decision answered Tunnel, its document behind its line. */
export const TENT = item({
  body: [{ type: 'block', block: block({ answer: 'Tunnel', by: ADA, at: '2026-10-20T09:20:00Z' }) }],
  done: done({ by: ADA }),
});
/** A work item whose turn ended, its session log behind its line. */
export const surveyed = (over: Partial<NonNullable<TimelineItem['work']>> = {}) =>
  item({ kind: 'work', form: 'work', title: 'Surveying the stylesheets', work: work({ state: 'idle', ...over }), done: done({ cause: 'turn_ended' }) });

export const drawn = (which: TimelineItem, over: Partial<Omit<ComponentProps<typeof Item>, 'item'>> = {}) => (
  <Item
    item={which}
    fresh={over.fresh ?? false}
    flash={over.flash ?? false}
    onFlashed={over.onFlashed ?? (() => undefined)}
    writes={over.writes ?? writes()}
  />
);

/** The item on the timeline, by the parts of its line. */
export async function lineOf(which: TimelineItem, discuss?: (link: string) => void) {
  const screen = await mount(<OnTimeline discuss={discuss}>{drawn(which)}</OnTimeline>);
  const line = screen.getByTestId('timeline.line');
  return {
    redraw: (next: TimelineItem) => screen.rerender(<OnTimeline discuss={discuss}>{drawn(next)}</OnTimeline>),
    root: screen.getByTestId('timeline.item'),
    line,
    icon: screen.getByTestId('timeline.line.kind'),
    title: screen.getByTestId('timeline.line.title'),
    time: screen.getByTestId('timeline.line.time'),
    said: screen.getByTestId('timeline.line.said'),
    open: screen.getByTestId('timeline.line.open'),
    undo: screen.getByTestId('timeline.line.undo'),
    link: screen.getByTestId('timeline.line.link'),
    discuss: screen.getByTestId('timeline.line.discuss'),
    debrief: screen.getByTestId('timeline.line.debrief'),
    attachment: screen.getByTestId('timeline.line.attachment'),
    job: screen.getByTestId('timeline.job'),
    pulse: screen.getByTestId('timeline.job.pulse'),
    pilots: screen.getByTestId('timeline.line.pilots'),
    menu: screen.getByTestId('timeline.line.menu'),
    address: screen.getByTestId('address'),
  };
}
