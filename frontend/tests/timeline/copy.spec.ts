/**
 * The copy buttons of the timeline and a document (D7): an action's prose as Pilot wrote it, from
 * its head (src/components/timeline/item-head.browser.test.tsx); a code block's source, from its top right in any prose,
 * under the mouse off a phone (src/components/shared/markdown.browser.test.tsx) and always on one; a document's text as written, front matter, prose
 * and blocks, from its opened head before the link icon and Discuss. Each answers as every copy
 * button does (F187.4): the check in the success green for 1.5 s and a toast once copied, an error
 * toast and no check where the browser refuses the copy. A reply's copy in the chat is in
 * tests/chat/chat-tab/chat-tab.spec.ts, the link icon's in src/components/shared/link-button.browser.test.tsx.
 */

import type { Locator } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { allowClipboard, copied, expectCopied } from '../support/clipboard';
import { makeUnique } from '../support/helpers';

const TENT = '```decision id=D1\noptions:\n  - Dome: up in five minutes\n  - Tunnel\nrecommend: Dome\n```';
const TRIP = `---\nsummary: Where we go.\n---\n\nWe leave on **Friday**.\n\n## Which tent?\n\n${TENT}\n\nWe pack on Thursday.\n`;

const box = async (part: Locator) => (await part.boundingBox())!;

test.describe('A document’s copy', () => {
  test('stands in its opened head before the link icon and Discuss and copies its text as written, its front matter, prose and blocks', async ({
    context,
    page,
    people,
    projects,
    overlay,
  }) => {
    await allowClipboard(context);
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Text'), members: [me.handle!] });
    const document = await projects.place(id, { kind: 'document', title: 'The trip', text: TRIP });
    const { text } = await projects.document(document);
    await overlay.open(id, document);

    await expect(overlay.copy).toHaveAttribute('title', 'Copy the document’s text');
    const [copy, link, discuss] = await Promise.all([box(overlay.copy), box(overlay.link), box(overlay.discuss)]);
    expect(copy.x + copy.width).toBeCloseTo(link.x, 0);
    expect(link.x + link.width).toBeCloseTo(discuss.x, 0);
    expect(copy.y).toBeCloseTo(discuss.y, 0);

    await overlay.copy.click();
    await expectCopied(page, overlay.copy, 'Document’s text copied');
    const got = await copied(page);
    expect(got).toBe(text);
    expect(got).toContain('summary: Where we go.');
    expect(got).toContain('We leave on **Friday**.\n\n## Which tent?');
    expect(got).toContain(TENT);
    expect(got).toContain('We pack on Thursday.');
    await expect(overlay.copy).toHaveAttribute('data-copy-state', 'idle');
  });
});
