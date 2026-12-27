/** What is no link of Pilot's own though it stands on this stage, an address the page cannot read (F185), where each kind of text draws it. */

import { expect, test } from 'vitest';
import { LinkedText } from '@/components/shared/linked-text';
import { Markdown } from '@/components/shared/markdown';
import { mount } from '@/testing/mount';

test('an address holding an escape that does not decode is any other link in an item and a person’s message, plain in a title, and such a quote no quote', async () => {
  const sale = `${window.location.origin}/projects/50%off/items/1`;
  const lone = `${window.location.origin}/projects/50%/items/1`;
  const later = `${window.location.origin}/projects/camping/items/1%zz`;
  const screen = await mount(
    <>
      <div data-testid="title"><LinkedText text={`Before ${lone}`} /></div>
      <div data-testid="text"><Markdown text={`Read ${sale}, [the sale](${sale}) and ${later}.\n`} /></div>
      <div data-testid="message"><Markdown typed text={`About ${sale} and [that quote](pilot-quote:item/%zz).`} /></div>
    </>,
  );

  const links = [...screen.getByTestId('text').element().querySelectorAll('a')];
  expect(links.map((link) => link.textContent)).toEqual([sale, 'the sale', later]);
  for (const link of links) expect(link.target).toBe('_blank');
  const title = screen.getByTestId('title').element();
  expect(title.textContent).toBe(`Before ${lone}`);
  const message = screen.getByTestId('message').element();
  expect(message.textContent!.trim()).toBe(`About ${sale} and that quote.`);
  for (const part of [title, links[0]!.closest('.prose')!, message]) expect(part.querySelector('.ref, [data-testid="chat.quote"]')).toBeNull();
});
