/**
 * The words of the chips in an item's head stand in their pills where the shared chip's do: a work
 * item's env chip and an urgent item's Urgent, against a "for" chip. A draft's Draft chip and a
 * card's counts lift theirs a pixel (project-head.browser.test.tsx, document-card.browser.test.tsx),
 * which is theirs alone.
 */

import { expect, test } from 'vitest';
import { lift } from '@/testing/chips';
import { drawn } from '@/testing/item-line';
import { mount } from '@/testing/mount';
import { ADA, OnTimeline } from '@/testing/on-timeline';
import { item, prose, work } from '@/testing/timeline';

test('the env chip’s and the Urgent chip’s words stand in their pills where a shared chip’s do, a pill as high: the Draft chip’s lift is its own', async () => {
  const screen = await mount(
    <OnTimeline>
      {drawn(item({ id: 'notice', kind: 'notice', title: 'For Ada', body: [prose('A note for Ada.')], for_user: ADA, urgent: true }))}
      {drawn(item({ id: 'work', kind: 'work', form: 'work', title: 'Surveying the stylesheets', work: work({ environment: { id: 'env-1', name: 'example-1' } }) }))}
    </OnTimeline>,
  );
  const shared = lift(screen.getByTestId('timeline.item.for').element());
  for (const chip of ['timeline.item.urgent', 'timeline.work.environment']) {
    const own = lift(screen.getByTestId(chip).element());
    expect(own.lift, chip).toBeCloseTo(shared.lift, 1);
    expect(own.height, chip).toBeCloseTo(shared.height, 1);
  }
});
