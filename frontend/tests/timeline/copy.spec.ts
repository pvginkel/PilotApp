/**
 * The copies of a document's opened head, on the page's own clipboard (D7, F187.3): its text as
 * written, front matter, prose and blocks, as the record holds it, and its item's full link. Where
 * the two stand and what a press on one shows are src/components/overlay/overlay-head.browser.test.tsx's
 * and document-head.browser.test.tsx's beside it; an action's copy is
 * src/components/timeline/item-head.browser.test.tsx's, a code block's
 * src/components/shared/markdown.browser.test.tsx's, the link icon's link-button.browser.test.tsx's
 * there. A reply's copy in the chat is src/components/chat/reply-end.browser.test.tsx's, its links the
 * full ones tests/chat/chat-tab/chat-tab.spec.ts's.
 */

import { test, expect } from '../support/fixtures';
import { allowClipboard, copied, expectCopied } from '../support/clipboard';
import { makeUnique } from '../support/helpers';

const TENT = '```decision id=D1\noptions:\n  - Dome: up in five minutes\n  - Tunnel\nrecommend: Dome\n```';
const TRIP = `---\nsummary: Where we go.\n---\n\nWe leave on **Friday**.\n\n## Which tent?\n\n${TENT}\n\nWe pack on Thursday.\n`;

test.describe('A document’s head', () => {
  test('copies its text as written, its front matter, prose and blocks, and, from the link icon beside, its full link', { tag: '@wire' }, async ({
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
    const { text, link } = await projects.document(document);
    await overlay.open(id, document);

    await overlay.copy.click();
    await expectCopied(page, overlay.copy, 'Document’s text copied');
    const got = await copied(page);
    expect(got).toBe(text);
    for (const part of ['summary: Where we go.', 'We leave on **Friday**.\n\n## Which tent?', TENT, 'We pack on Thursday.']) expect(got).toContain(part);

    await overlay.link.click();
    await expect(overlay.link).toHaveAttribute('data-copy-state', 'success');
    expect(await copied(page)).toBe(link);
  });
});
