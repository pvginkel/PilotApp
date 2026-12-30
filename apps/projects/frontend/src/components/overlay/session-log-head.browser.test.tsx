/**
 * A work item's session log's head (F69): "Session log", the session's id its tooltip, over the item's
 * title and, once its start has an environment, a dot and its env chip, going nowhere though
 * environments link; before it, no chip and no dot. Its tail then: the cue "Paused", standing still,
 * while the pause holds its start (F69.2, W2), or a failed start's error over "Failed" (F125). A log
 * whose address names no work item of the project reads that it did not load. That the log is told
 * live is tests/work/session-log/turns.spec.ts's.
 */

import { createRef } from 'react';
import { describe, expect, test } from 'vitest';
import { SessionLogSheet } from '@/components/overlay/session-log-sheet';
import { linker } from '@/lib/links';
import { textsOf } from 'pilot-ui/testing/boxes';
import { recordsOf, server } from '@/testing/chat-lines';
import { mount } from '@/testing/mount';
import { InProject } from '@/testing/on-timeline';
import { logOf, sentTurns, SESSION } from '@/testing/session-log';
import { work } from '@/testing/timeline';
import { writes } from '@/testing/writes';

const TITLE = 'Surveying the stylesheets';
const SENT = sentTurns('Survey the stylesheets.');

test('is “Session log”, the session’s id its tooltip, over the item’s title and its env chip after a dot, the name going nowhere', async () => {
  const link = linker({
    ticket_id_pattern: '[A-Z]+-\\d+',
    ticket_url_template: 'https://tracker.example.com/issue/{id}',
    environment_link_base_url: 'https://kubecoder.example.com',
    environments: [{ id: 'env-1', name: 'example-1' }],
  });
  const { title, sub, environment, environmentIcon } = await logOf({ work: work(), sent: SENT }, { link });
  await expect.element(title).toHaveTextContent('Session log');
  await expect.element(title).toHaveAttribute('title', `Session ${SESSION}`);
  await expect.element(environment).toHaveTextContent('example-1');
  await expect.element(environment).toHaveAttribute('title', 'example-1');
  await expect.element(environment).toHaveClass('chip', 'env');
  expect(sub.css('a, [role="link"]').query()).toBeNull();
  await expect.element(environmentIcon).not.toBeVisible();
  expect(sub.element().textContent).toBe(`${TITLE}·example-1`);
});

describe('Before its start has an environment it names none, and no dot ends its line', () => {
  test('while the pause holds the start, its cue “Paused” with no dots and no tail', async () => {
    const { title, sub, environment, cue, dots, tail } = await logOf({
      work: work({ state: 'held', held_reason: 'paused', environment: null, started_at: null }),
      sent: SENT,
    });
    await expect.element(cue).toHaveTextContent('Paused');
    expect(dots.query()).toBeNull();
    expect(tail.query()).toBeNull();
    await expect.element(title).toHaveAttribute('title', `Session ${SESSION}`);
    expect(environment.query()).toBeNull();
    expect(sub.element().textContent).toBe(TITLE);
  });

  test('once the start failed, its error over “Failed” and the time', async () => {
    const error = 'The node has no room for another environment.';
    const { title, sub, environment, body, failures, cue, tail } = await logOf({
      work: work({ state: 'failed', error, environment: null, started_at: null }),
      // The server's own records of a start, which fall in no turn.
      records: recordsOf(server({ type: 'starting', text: 'Preparing example-1…' }, null), server({ type: 'start-failed', reason: error }, null)),
      sent: SENT,
    });
    expect(textsOf(failures)).toEqual([error]);
    // Said once, though the item gives it too.
    expect(body.element().textContent!.split(error)).toHaveLength(2);
    await expect.element(tail).toHaveTextContent('Failed · 11:00');
    expect(cue.query()).toBeNull();
    await expect.element(title).toHaveAttribute('title', `Session ${SESSION}`);
    expect(environment.query()).toBeNull();
    expect(sub.element().textContent).toBe(TITLE);
  });
});

test('one whose address names no work item of the project reads “The session log did not load.”', async () => {
  const screen = await mount(
    <InProject>
      <div className="stage">
        <SessionLogSheet sessionId={SESSION} item={undefined} work={undefined} failed onRetry={writes().retry} body={createRef()}>
          The turn ended.
        </SessionLogSheet>
      </div>
    </InProject>,
  );
  await expect.element(screen.getByTestId('overlay.failed')).toHaveTextContent('The session log did not load.');
  expect(screen.getByTestId('overlay').element().textContent).not.toContain('The turn ended.');
});
