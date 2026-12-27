/** A document Pilot's alert stands on, its Send waiting on another item's ask; and the alert's parts, wherever it is drawn. */

import type { Locator } from 'vitest/browser';
import type { TimelineItem } from '@/hooks/use-timeline';
import { inline, section } from '@/testing/document';
import { block, option, prose } from '@/testing/timeline';

/** What to answer first, as the alert's first paragraph reads, and its second. */
export const FIRST = 'Answer Which field? first: sending this books the gear for the field it names.';
export const THEN = 'The rental closes its list on Thursday.';

export const ALERT: NonNullable<TimelineItem['send_alert']> = {
  text: `Answer **Which field?** first: sending this books the gear for the field it names.\n\n${THEN}`,
  awaits: { item: 'field', block: 'D1', title: 'Which field?' },
};

/** The gear's document, longer than its tab is high, its two decisions each with a recommendation. */
export const GEAR = inline({
  title: 'The gear',
  send_alert: ALERT,
  body: [
    prose('We walk the north shore to the ridge and camp below it. '.repeat(60)),
    ...section('The tent', block({ options: [option('Rent', { recommended: true }), option('Borrow')] })),
    ...section('The stove', block({ id: 'D2', options: [option('Gas', { recommended: true }), option('Spirit')] })),
  ],
});

export function alertIn(within: Locator) {
  const root = within.getByTestId('timeline.item.send-alert');
  return {
    root,
    paragraphs: root.css('.da-text p'),
    go: root.getByTestId('timeline.item.send-alert.go'),
    /** A phone's chevron. */
    toggle: root.getByTestId('timeline.item.send-alert.toggle'),
  };
}
