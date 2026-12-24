/**
 * Prose headings (A7): a heading reads as one, sized and bold as
 * src/components/shared/markdown.browser.test.tsx says, and keeps its space above wherever it falls, a heading that opens a later part of a text included, after a prose part, a
 * block or an item's ask. Only a text's first part starts flush. A reply's texts after its steps are
 * src/components/chat/reply.browser.test.tsx's, and a writer's reply to a clarification is
 * src/components/overlay/clarification.browser.test.tsx's.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { headingOf } from '../support/prose';

const TENT = '```decision id=D1\noptions:\n  - Dome\n  - Tunnel\n```';
// Two blocks, so that it is a document and no one-ask item; each block's section a part of its own.
const PARTS = [
  '---\ntitle: The trip\n---\n',
  '## Start\n\nWe leave on Friday.\n',
  '## Which tent?\n\nThe dome is lighter.\n',
  `${TENT}\n`,
  '### After the block\n\nWe pack on Thursday.\n',
  '## How many nights?\n',
  '```question id=Q1\n```\n',
].join('\n');
const ACTION = 'Plug the lamp in.\n\n```action id=A1\n```\n\n## Afterwards\n\nTell me what it says.\n';

test.describe('A prose heading', () => {
  test('that opens a later part of a document keeps its space above, after a prose part and after a block, inline and in the document’s tab; the first part starts flush', async ({
    people,
    projects,
    timeline,
    overlay,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Parts'), members: [me.handle!] });
    const placed = await projects.place(id, { kind: 'document', title: 'The trip', text: PARTS });
    await timeline.open(id);

    for (const document of [timeline.item(placed).root.getByTestId('timeline.item.document'), overlay.document]) {
      if (document === overlay.document) await overlay.open(id, placed);
      const start = await headingOf(document.getByRole('heading', { name: 'Start' }));
      expect(start).toMatchObject({ opens: true, first: true, above: 0, gap: 0 });

      const tent = await headingOf(document.getByRole('heading', { name: 'Which tent?' }));
      expect(tent).toMatchObject({ opens: true, first: false });
      expect(tent.above).toBeCloseTo(1.4 * tent.size, 1);
      expect(tent.gap).toBeGreaterThanOrEqual(tent.above - 0.5);

      const after = await headingOf(document.getByRole('heading', { name: 'After the block' }));
      expect(after).toMatchObject({ opens: true, first: false });
      expect(after.above).toBeCloseTo(1.2 * after.size, 1);
      expect(after.gap).toBeGreaterThanOrEqual(after.above - 0.5);
    }
  });

  test('that opens an item’s text after its ask keeps its space above', async ({ people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Ask'), members: [me.handle!] });
    const placed = await projects.place(id, { kind: 'action', title: 'Light the hall', text: ACTION });
    await timeline.open(id);

    const afterwards = await headingOf(timeline.item(placed).root.getByRole('heading', { name: 'Afterwards' }));
    expect(afterwards).toMatchObject({ opens: true, first: false });
    expect(afterwards.above).toBeCloseTo(1.4 * afterwards.size, 1);
    expect(afterwards.gap).toBeGreaterThanOrEqual(afterwards.above - 0.5);
  });
});
