/**
 * A work item's session log's working cue under its records (F69.2, F40.2): its icon under the step
 * lines' over it, each on the middle of its words' capitals, its dots dancing. The step lines are
 * src/components/chat/reply-steps.browser.test.tsx's, and that the records and the cue come as the
 * session runs tests/work/session-log/turns.spec.ts's.
 */

import { expect, test } from 'vitest';
import { answered, called, recordsOf } from '@/testing/chat-lines';
import { iconOf } from '@/testing/lines';
import { mount } from '@/testing/mount';
import { InProject } from '@/testing/on-timeline';
import { SessionLog } from '@/testing/session-log';
import { work } from '@/testing/timeline';

test('stands under a run of calls, its icon under the run’s, each on the middle of its words’ capitals', async () => {
  const records = recordsOf(
    called('read', 'Read', { file_path: '/work/Example/README.md' }),
    answered('read', '# Example'),
    called('list', 'Bash', { command: 'ls', description: 'List the files' }),
    answered('list', 'README.md'),
  );
  const screen = await mount(
    <InProject>
      <div className="stage">
        <SessionLog work={work()} records={records} />
      </div>
    </InProject>,
  );
  const run = screen.getByTestId('chat.run').getByRole('button');
  const line = screen.getByTestId('session-log.cue').getByTestId('chat.cue');
  await expect.element(run).toHaveTextContent('Read a file, ran a command · 2 steps');
  await expect.element(line.getByTestId('chat.cue.dots')).toBeVisible();

  const [over, under] = [iconOf(run), iconOf(line)];
  expect(Math.abs(over.off)).toBeLessThanOrEqual(0.5);
  expect(Math.abs(under.off)).toBeLessThanOrEqual(0.5);
  expect(under.left).toBe(over.left);
  expect(under.inLine).toBe(over.inLine);
});
