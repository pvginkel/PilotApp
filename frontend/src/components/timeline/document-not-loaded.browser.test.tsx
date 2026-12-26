/**
 * A registered document whose read at its run's end failed (F85.1): on the timeline its card, under
 * its file's name with *Did not load* beside it, no text's words and its Reviewed; opened, its head
 * over "The document did not load." and Reviewed in its foot. Where *Did not load* stands in the
 * title's line is item-title.browser.test.tsx's, and that a real read's failure comes so, and its
 * Reviewed closes it, tests/work/registered.spec.ts's.
 */

import { expect, test } from 'vitest';
import { boxOfItem } from '@/testing/item-box';
import { AT_PROJECT } from '@/testing/on-timeline';
import { documentOf, sheetOf } from '@/testing/sheet';
import { item } from '@/testing/timeline';

const survey = item({ kind: 'review', title: null, file_name: 'survey.md', body: null });

test('is a card under its file’s name that says it did not load, with no time to read and no summary, its Open and its Reviewed', async () => {
  const { root, title } = await boxOfItem(survey);
  const part = (name: string) => root.getByTestId(`timeline.item.${name}`);

  await expect.element(root).toHaveAttribute('data-state', 'open');
  await expect.element(title).toHaveTextContent('survey.md');
  await expect.element(part('card')).toHaveAttribute('data-read', 'failed');
  await expect.element(part('did-not-load')).toHaveTextContent('Did not load');
  for (const none of [part('read-time'), part('summary'), root.getByTestId('timeline.writing')]) expect(none.query()).toBeNull();
  await expect.element(part('open')).toHaveAttribute('href', `${AT_PROJECT}/documents/${survey.id}`);
  await expect.element(part('reviewed')).toBeEnabled();
});

test('opens to “The document did not load.” under its file’s name, with no strip, Reviewed in its foot', async () => {
  const { screen, title } = await sheetOf({ data: documentOf(survey) });

  await expect.element(title).toHaveTextContent('survey.md');
  await expect.element(screen.getByTestId('overlay.failed')).toHaveTextContent('The document did not load.');
  expect(screen.getByTestId('overlay.pilot-strip').query()).toBeNull();
  await expect.element(screen.getByTestId('overlay.foot').getByTestId('overlay.reviewed')).toBeVisible();
});
