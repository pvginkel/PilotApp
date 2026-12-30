/**
 * An open document as its tab draws it, untouched (F28.2, F28.3): its title bold, its step and a
 * segment for each block in its head, with no status; its summary leading its body, then its prose
 * and its blocks in their order, each under its heading, and *Send answers*, which waits for the
 * action. And a done one with a job of Pilot's on a phone, its Undo and Discuss staying on the head's
 * top line, over the job's row (F28.10). The head's lines and a job's words are
 * document-head.browser.test.tsx's, where the tab stands tests/timeline/overlay.spec.ts's.
 */

import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { boxOf } from 'pilot-ui/testing/boxes';
import { classesIn, documentIn, trip } from '@/testing/document';
import { ADA } from '@/testing/on-timeline';
import { documentOf, sheetOf } from '@/testing/sheet';
import { done, prose, work } from '@/testing/timeline';

const SUMMARY = 'Where we go, what we take and who drives.';

test('a document in its tab has its title bold, its step and its segments in its head, and no status; the summary leads its body, then its prose and its blocks as written; Send answers waits for its action', async () => {
  const data = documentOf({ title: 'The trip', summary: SUMMARY, step: { id: 'build', title: 'Build the card' }, body: trip() });
  const { screen, root, title, document } = await sheetOf({ data });
  const { segments, unsent, edited, writing, blockAt, send } = documentIn(root);
  await expect.element(title).toHaveTextContent('The trip');
  expect(getComputedStyle(title.element()).fontWeight).toBe('600');
  await expect.element(screen.getByTestId('overlay.step')).toHaveTextContent('Build the card');
  await expect.element(segments).toHaveLength(3);
  for (const none of [unsent, edited, writing, screen.getByTestId('overlay.done-chip')]) expect(none.query()).toBeNull();

  await expect.element(screen.getByTestId('overlay.summary')).toHaveTextContent(SUMMARY);
  expect(classesIn(screen.getByTestId('overlay.body').css('.column'))).toEqual(['lead', 'sheet-doc']);
  expect(classesIn(document)).toEqual(['prose', 'prose', 'block open', 'prose', 'block open', 'prose', 'block open', 'prose']);
  await expect.element(blockAt('D1').kind).toHaveTextContent('Decision');
  await expect.element(blockAt('Q1').field).toHaveAttribute('placeholder', 'Default: Lake Garda');
  await expect.element(blockAt('A1').done).toHaveTextContent('Done');
  await expect.element(send).toHaveTextContent('Send answers');
  await expect.element(send).toBeDisabled();
});

test('on a phone a done document’s running job takes a row of its own under the head’s lines, its dot level with the title, Undo and Discuss staying on the top line', async () => {
  await page.viewport(390, 844);
  const data = documentOf(
    {
      title: 'The route',
      body: [prose('We take the high road over the pass.')],
      done: done({ cause: 'marked', by: ADA, undo: true }),
      job: { id: '00000000-0000-4000-8000-0000000000b1', title: 'Deciding what is next', work: work({ state: 'held', held_reason: 'paused', pilots_own: true, environment: null, started_at: null }) },
    },
    'We take the high road over the pass.\n',
  );
  const { screen, title } = await sheetOf({ data, view: true });
  const part = (name: string) => screen.getByTestId(`overlay.${name}`);
  await expect.element(part('job')).toHaveAttribute('data-form', 'running');
  const [back, state, job, undo, discuss] = ['back', 'state', 'job', 'undo', 'discuss'].map((name) => boxOf(part(name))) as [DOMRect, DOMRect, DOMRect, DOMRect, DOMRect];
  expect(job.top).toBeGreaterThanOrEqual(Math.max(back.bottom, state.bottom) - 1);
  expect(Math.abs(boxOf(part('job.pulse')).left - boxOf(title).left)).toBeLessThanOrEqual(1);
  for (const each of [undo, discuss]) expect(each.bottom).toBeLessThanOrEqual(job.top);
});
