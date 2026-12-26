/**
 * The session log of a job of Pilot's own, the setup (F26.3, F26.4): its head names no environment,
 * the store's; what the server sent it stands as Pilot's message, as a worker's brief does; and once
 * retried its tail says under how it failed that it was, and when, the words the link to the retry's
 * log. That the log opens on the real session, and the link takes its place with the retry's, is
 * tests/projects/create-project.spec.ts's.
 */

import { expect, test } from 'vitest';
import { AT_PROJECT } from '@/testing/on-timeline';
import { logOf, sentTurns, SESSION } from '@/testing/session-log';
import { work } from '@/testing/timeline';

const SETUP = 'Setting up the project';
const FRESH = '00000000-0000-4000-8000-0000000000b2';
const BRIEF = sentTurns('The plan: plan.json, empty.');
const setup = (over: Parameters<typeof work>[0] = {}) => work({ pilots_own: true, setup: true, environment: { id: 'env-store', name: 'pilot-projects-1' }, ...over });

test('names the setup and no environment, its brief Pilot’s message', async () => {
  const { title, item, environment, sentTexts, retried } = await logOf({ work: setup(), sent: BRIEF, over: { title: SETUP } });

  await expect.element(item).toHaveTextContent(SETUP);
  await expect.element(title).toHaveAttribute('title', `Session ${SESSION}`);
  expect(environment.query()).toBeNull();
  await expect.element(sentTexts).toHaveTextContent('The plan: plan.json, empty.');
  expect(retried.query()).toBeNull();
});

test('retried, says under how it failed that it was and when, the words the link to the retry’s log', async () => {
  const failed = setup({ state: 'failed', error: 'The model is overloaded.' });
  const { redraw, tail, retried, retriedLink, address } = await logOf({ work: failed, sent: BRIEF, over: { title: SETUP } });
  await expect.element(tail).toHaveAttribute('data-mark', 'failed');
  expect(retried.query()).toBeNull();

  await redraw({ work: { ...failed, retried: { id: FRESH, at: '2026-10-20T09:40:00Z' } }, sent: BRIEF, over: { title: SETUP } });
  await expect.element(retried).toHaveTextContent('Retried as a new job · 11:40');
  await expect.element(tail).toHaveAttribute('data-mark', 'failed');
  await expect.element(tail).toMatchTextContent('Failed');
  await expect.element(retriedLink).toHaveTextContent('Retried as a new job');
  await retriedLink.click();
  await expect.element(address).toHaveTextContent(`${AT_PROJECT}/sessions/${FRESH}`);
});
