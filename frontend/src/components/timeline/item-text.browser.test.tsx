/** Where an open item asks: in its prose, in the place of its block (F31), what comes after it under it. */

import { expect, test } from 'vitest';
import { ItemText } from '@/components/timeline/item';
import type { BodyPart } from '@/hooks/use-timeline';
import { mount } from '@/testing/mount';
import { OnTimeline } from '@/testing/on-timeline';
import { block } from '@/testing/timeline';

const prose = (markdown: string): BodyPart => ({ type: 'prose', markdown, section: null });

test('An item’s ask stands inline in its prose, in its block’s place: the prose that asks, the ask, the prose after it', async () => {
  const body = [prose('Which tent for the trip?'), { type: 'block', block: block() } satisfies BodyPart, prose('We leave on Friday.')];
  const screen = await mount(
    <OnTimeline>
      <article className="item open">
        <div className="item-body">
          <ItemText body={body} ask={<section className="block solo open">Dome or Tunnel</section>} />
        </div>
      </article>
    </OnTimeline>,
  );
  await expect.element(screen.getByTestId('timeline.item.text')).toHaveTextContent('Which tent for the trip?');
  await expect.element(screen.css('.item-after')).toHaveTextContent('We leave on Friday.');
  const parts = [...screen.css('.item-body').element().children].map((part) => part.className || part.getAttribute('data-testid'));
  expect(parts).toEqual(['timeline.item.text', 'block solo open', 'item-after']);
});
