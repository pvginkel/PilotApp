/** What is no link of Pilot's own though it stands on this stage, an address the page cannot read and one of Chat's or the dashboard's (F185), where each kind of text draws it. */

import { expect, test } from 'vitest';
import { LinkedText } from '@/components/shared/linked-text';
import { Markdown } from '@/components/shared/markdown';
import { isOwn } from '@/lib/permalinks';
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

test('an address of Chat’s or the dashboard’s, which names no project, is no link of Pilot’s own, where a project’s is whose name begins as theirs', () => {
  const chat = `${window.location.origin}/projects/chat/0190c2f4-7d1a-7c3e-9b42-5f2d8a1e6c30`;
  const list = `${window.location.origin}/projects/chat`;
  const dashboard = `${window.location.origin}/projects/dashboard#t=qw&by=project&m=cost.sum&col=none`;
  for (const href of [chat, list, dashboard]) expect(isOwn(href), href).toBe(false);
  for (const own of ['chatter', 'dashboards/items/3', 'camping#chat/new']) expect(isOwn(`${window.location.origin}/projects/${own}`), own).toBe(true);
});

test('a link to a chat is any other link in an item, as written and opened in a new tab, and plain in a title', async () => {
  const chat = `${window.location.origin}/projects/chat/0190c2f4-7d1a-7c3e-9b42-5f2d8a1e6c30`;
  const screen = await mount(
    <>
      <div data-testid="title"><LinkedText text={`As said in ${chat}`} /></div>
      <div data-testid="text"><Markdown text={`As said in ${chat} and [the chat](${chat}).\n`} /></div>
    </>,
  );
  const links = [...screen.getByTestId('text').element().querySelectorAll('a')];
  expect(links.map(({ textContent, href, target }) => ({ textContent, href, target }))).toEqual([
    { textContent: chat, href: chat, target: '_blank' },
    { textContent: 'the chat', href: chat, target: '_blank' },
  ]);
  const title = screen.getByTestId('title').element();
  expect(title.textContent).toBe(`As said in ${chat}`);
  expect(title.querySelector('a, .ref')).toBeNull();
});
