/** A work item's one line as its open box draws it (F26.1, F26.2, W2); its words are src/lib/utils/status-labels.test.ts's. */

import type { ReactNode } from 'react';
import { describe, expect, test } from 'vitest';
import { Line } from '@/components/timeline/work';
import { boxOf } from 'pilot-ui/testing/boxes';
import { iconOf } from '@/testing/lines';
import { mount } from '@/testing/mount';
import { work } from '@/testing/timeline';

type Work = ReturnType<typeof work>;
type CurrentLine = NonNullable<Work['current_line']>;

const AT = '2026-10-20T09:20:00Z';

const on = (over: Partial<CurrentLine>) => work({ current_line: { state: 'working', since: AT, text: null, step: null, agent: null, task: null, ...over } });

/** The lines of sessions, each in an open work item's box. */
const boxed = (...works: Work[]): ReactNode => works.map((each, index) => <article key={index} className="item open"><Line work={each} /></article>);

describe('A work item’s line', () => {
  test('is as high without code in its words as with, its icon on the middle of their capitals in both, the environment a call names in the mono face', async () => {
    const screen = await mount(
      boxed(on({ step: { tool: 'mcp__kubecoder-fleet__get_environment', input: { name: 'example-1' } } }), on({ step: { tool: 'Skill', input: { skill: 'survey' } } })),
    );
    const cues = screen.getByTestId('chat.cue');
    await expect.element(cues).toHaveLength(2);
    expect(cues.elements().map((cue) => cue.textContent)).toEqual(['Asking kubecoder-fleet get environment · example-1', 'Using Skill']);
    expect(cues.elements().map((cue) => [...cue.querySelectorAll('.mono')].map((code) => code.textContent))).toEqual([['example-1'], []]);

    const [code, plain] = [cues.first(), cues.last()].map((cue) => ({ ...iconOf(cue), height: boxOf(cue).height }));
    expect(plain!.height).toBe(code!.height);
    expect(plain!.inLine).toBe(code!.inLine);
    for (const icon of [code!, plain!]) expect(Math.abs(icon.off)).toBeLessThanOrEqual(0.5);
  });

  test('that waits on a command in the background has the hourglass, the command’s description after its words, and stands still', async () => {
    const screen = await mount(boxed(on({ state: 'background', task: { type: 'local_bash', description: 'Wait for the nightly import' } })));
    const line = screen.getByTestId('timeline.work.line');
    await expect.element(line).toMatchTextContent(/^Waiting on a background command\s*·\s*Wait for the nightly import$/);
    await expect.element(screen.getByTestId('timeline.work.detail')).toHaveTextContent('Wait for the nightly import');
    const element = line.element();
    expect(element.querySelector('svg')!.classList).toContain('lucide-hourglass');
    expect(element.querySelector('[data-testid="chat.cue.dots"]')).toBeNull();
    expect(element.getAnimations({ subtree: true })).toEqual([]);
  });

  test('of a stop has its time and, made elsewhere, its cause, and one that failed, shown as a stopped one is, its error', async () => {
    const screen = await mount(
      boxed(
        work({ state: 'stopped', stopped_at: AT }),
        work({ state: 'stopped', stopped_at: AT, stopped_cause: 'environment_error' }),
        work({ state: 'failed', error: 'The model is overloaded.' }),
      ),
    );
    const lines = screen.getByTestId('timeline.work.line');
    await expect.element(lines).toHaveLength(3);
    expect(lines.elements().map((line) => [line.dataset.state, line.textContent])).toEqual([
      ['stopped', 'Stopped · 11:20'],
      ['stopped', 'Stopped · 11:20 · example-1 is in error'],
      ['failed', 'Failed · The model is overloaded.'],
    ]);
    for (const line of lines.elements()) expect(line.classList).toContain('ended');
  });
});
