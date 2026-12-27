/**
 * Pilot's questions to a document's writer and the writer's reply (F52.2): a heading in the reply
 * reads as one, a step of the type scale over the reply's words, bold, its space above it (A7). The
 * box is clarification-box.browser.test.tsx's, and the round trip it tells of
 * tests/work/clarification.spec.ts's.
 */

import { createRef } from 'react';
import { expect, test } from 'vitest';
import { Clarifications } from '@/components/overlay/clarification';
import type { ItemDocument } from '@/hooks/use-document';
import { mount } from '@/testing/mount';
import { headingOf, scaleOf } from '@/testing/prose';
import { item } from '@/testing/timeline';

test('A heading in the writer’s reply reads as one: a step of the type scale over the reply’s words, bold, its space above it', async () => {
  const route: ItemDocument = {
    ...item({ kind: 'document', form: 'prose', title: 'The route' }),
    project_id: '00000000-0000-4000-8000-0000000000a1',
    text: '# The route\n',
    clarifications: [
      {
        asked_at: '2026-10-20T09:00:00Z',
        replied_at: '2026-10-20T09:05:00Z',
        questions: [{ block: 'D1', heading: 'Which road?', question: 'Is the shore road open?', asked_at: '2026-10-20T09:00:00Z', reply: null }],
        reply: 'It opens in April.\n\n### The ridge\n\nShut until May.',
        split: false,
      },
    ],
  };
  const screen = await mount(<Clarifications item={route} boxRef={createRef()} flashing={false} onFlashed={() => undefined} />);
  const reply = screen.getByTestId('overlay.clarification.reply');
  const [base, lg] = ['--text-base', '--text-lg'].map(scaleOf);
  expect(parseFloat(getComputedStyle(reply.getByText('Shut until May.').element()).fontSize)).toBe(base);
  const ridge = headingOf(reply.getByRole('heading', { name: 'The ridge' }).element());
  expect(ridge).toMatchObject({ size: lg, weight: '600', opens: false });
  expect(lg).toBeGreaterThan(base!);
  expect(ridge.above).toBeCloseTo(1.2 * lg!, 1);
});
