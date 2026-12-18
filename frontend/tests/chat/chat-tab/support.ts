/**
 * The helpers the Chat tab's tests share.
 */

import type { Locator } from '@playwright/test';
import { expect } from '../../support/fixtures';
import { projectAddress } from '../../support/projects';

export const ZONE = 'Europe/Amsterdam';

export const clock = (at: string) => new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: ZONE }).format(new Date(at));

// Invented lines in `claude`'s shapes (backend/tests/fixtures/raw/), each naming its conversation.
const CONVERSATION = '9b2e4c71-3a5d-4f8e-b6c0-2d7a1e5f9c38';
export const line = (value: object) => JSON.stringify({ ...value, session_id: CONVERSATION });
export const text = (id: string, words: string) =>
  line({ type: 'assistant', message: { id: `msg_${id}`, content: [{ type: 'text', text: words }] }, parent_tool_use_id: null });

/** The link of the project `id`'s thing at `path`, on the page's origin, as text writes it. */
export const linkTo = (id: string, path: string) => `${new URL(process.env.FRONTEND_URL!).origin}${projectAddress(id)}/${path}`;

/** A person's message in Markdown: emphasis, a line break, a list, code, words in angle brackets, a block of them, links. */
export const saidAsMarkdown = (link: string) =>
  [
    'The **dome** or the tunnel?',
    'Which is lighter:',
    '',
    '- the dome, P-12',
    '- the tunnel, from pvginkel/Example',
    '',
    `Run \`pilot.py plan task add\` with <task id>, as [the guide](https://example.com/guide) says, then ${link}.`,
    '',
    '<branch>',
    'on a line of its own',
  ].join('\n');

/** `message` draws `saidAsMarkdown()`'s words as Markdown. */
export async function expectMarkdown(message: Locator, backendUrl: string) {
  const paragraphs = message.locator('p');
  await expect(message.locator('strong')).toHaveText('dome');
  // A single line break stays a line break, where Markdown would join the two lines.
  await expect(paragraphs.first().locator('br')).toHaveCount(1);
  expect(await paragraphs.first().evaluate((each) => (each as HTMLElement).innerText)).toBe('The dome or the tunnel?\nWhich is lighter:');
  await expect(message.locator('li')).toHaveText(['the dome, P-12', 'the tunnel, from pvginkel/Example']);
  await expect(message.locator('code')).toHaveText('pilot.py plan task add');
  // Words in angle brackets as typed, a line of them too, its line break kept.
  await expect(paragraphs.nth(1)).toContainText('with <task id>, as the guide says, then Which tent we take.');
  expect(await paragraphs.nth(2).evaluate((each) => (each as HTMLElement).innerText)).toBe('<branch>\non a line of its own');

  // F93's links, and any other, underlined on the bubble; a ticket id and a repo open in a new tab.
  const ticket = message.getByRole('link', { name: 'P-12' });
  await expect(ticket).toHaveAttribute('href', `${backendUrl}/tickets/P-12`);
  await expect(message.getByRole('link', { name: 'pvginkel/Example' })).toHaveAttribute('href', 'https://github.com/pvginkel/Example');
  const guide = message.getByRole('link', { name: 'the guide' });
  await expect(guide).toHaveAttribute('target', '_blank');
  for (const each of [ticket, guide]) await expect(each).toHaveCSS('text-decoration-line', 'underline');

  // A link of Pilot's own is the thing's name, its icon before it, in the link colour and not underlined.
  const reference = message.getByTestId('reference');
  await expect(reference).toHaveText('Which tent we take');
  await expect(reference).toHaveClass(/\bref\b/);
  await expect(reference.locator('.ref-lead svg.ref-icon')).toHaveCount(1);
  await expect(reference).toHaveCSS('text-decoration-line', 'none');
}

export const EMPTY = 'Ask Pilot about this project: how a session is going, what an item means, a change to the plan. Discuss on an item quotes it here.';

// A reply long enough to fill the tab's view.
export const LONG = ['The route, stage by stage:', '', ...Array.from({ length: 30 }, (_, index) => `${index + 1}. Stage ${index + 1}, by the lake.`)].join('\n');
