/** A document of the camping trip's, invented, its blocks each under its heading; and a document's parts wherever it is drawn: inline, as its card, or opened in its tab. */

import type { Locator } from 'vitest/browser';
import type { Block, BodyPart, TimelineItem } from '@/hooks/use-timeline';
import { blockIn } from '@/testing/item-box';
import { block, item, option, prose } from '@/testing/timeline';

/** A block's own section of a document's text: its heading, the words under it, and the block. */
export const section = (heading: string, asked: Block, words = ''): BodyPart[] => [
  prose(`## ${heading}${words && `\n\n${words}`}`, asked.id),
  { type: 'block', block: { ...asked, section: { heading } } },
];

export const TENT = block({ options: [option('Dome', { text: 'up in five minutes', recommended: true }), option('Tunnel')] });
export const PITCH = block({ id: 'Q1', kind: 'question', default: 'Lake Garda' });
export const VAN = block({ id: 'A1', kind: 'action' });

/** The trip's text: a decision and a question, each with a recommendation, and an action, none answered unless given so. */
export const trip = ({ tent = TENT, pitch = PITCH, van = VAN, end = 'We pack on Thursday.' } = {}): BodyPart[] => [
  prose('We leave on Friday.'),
  ...section('Which tent?', tent),
  ...section('Where do we pitch?', pitch),
  ...section('Book the van', van),
  prose(end, 'A1'),
];

/** A document short enough to stand inline, the trip's unless its body is given. */
export const inline = (over: Partial<TimelineItem> = {}): TimelineItem =>
  item({ kind: 'document', title: 'The trip', body: trip(), word_count: 43, read_minutes: 1, ...over });

/** A document's parts in `root`, its item on the timeline or its tab. */
export function documentIn(root: Locator) {
  const [segments, lines] = [root.getByTestId('timeline.segment'), root.getByTestId('timeline.settled.line')];
  /** A settled section's line or its head, by its parts. */
  const settled = (part: 'line' | 'head', blockId: string) => {
    const at = root.css(`[data-testid="timeline.settled.${part}"][data-section="${blockId}"]`);
    return {
      root: at,
      avatar: at.css('.avatar'),
      heading: at.getByTestId('timeline.settled.heading'),
      answer: at.getByTestId('timeline.settled.answer'),
      note: at.getByTestId('timeline.settled.note'),
    };
  };
  return {
    /** Its prose and its blocks, in their box; none in a card. */
    text: root.css('.inline-doc, .sheet-doc'),
    blocks: root.getByTestId('timeline.block'),
    blockAt: (id: string) => blockIn(root.css(`[data-testid="timeline.block"][data-block-id="${id}"]`)),
    bar: root.getByTestId('timeline.segments'),
    segments,
    segment: (id: string) => root.css(`[data-testid="timeline.segment"][data-segment="${id}"]`),
    /** The lists of settled sections' lines, the lines, and one's line and its head once opened. */
    lists: root.getByTestId('timeline.settled'),
    lines,
    line: (id: string) => settled('line', id),
    head: (id: string) => settled('head', id),
    send: root.getByTestId('timeline.item.send'),
    unsent: root.getByTestId('timeline.item.unsent'),
    edited: root.getByTestId('timeline.item.edited'),
    writing: root.getByTestId('timeline.writing'),
  };
}

/** The classes of the elements in `box`, in their order. */
export const classesIn = (box: Locator): string[] => [...box.element().children].map((part) => part.className);
