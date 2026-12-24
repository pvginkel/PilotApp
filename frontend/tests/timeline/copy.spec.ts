/**
 * The copy buttons of the timeline and a document (D7): an action's prose as Pilot wrote it, from
 * its head (src/components/timeline/item-head.browser.test.tsx); a code block's source, from its top right in any prose,
 * under the mouse off a phone and always on one; a document's text as written, front matter, prose
 * and blocks, from its opened head before the link icon and Discuss. Each answers as every copy
 * button does (F187.4): the check in the success green for 1.5 s and a toast once copied, an error
 * toast and no check where the browser refuses the copy. A reply's copy in the chat is in
 * tests/chat/chat-tab/chat-tab.spec.ts, the link icon's in tests/timeline/link-pair.spec.ts.
 */

import type { Locator } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { allowClipboard, copied, expectCopied } from '../support/clipboard';
import { makeUnique } from '../support/helpers';

const COMMAND = 'kc lamp on --room "hall"\nkc lamp status';
const BEFORE = `Plug the **lamp** in, then run:\n\n\`\`\`sh\n${COMMAND}\n\`\`\``;
const AFTER = 'Tell me what it _says_.';
const ACTION = `${BEFORE}\n\n\`\`\`action id=A1\n\`\`\`\n\n${AFTER}\n`;
const TENT = '```decision id=D1\noptions:\n  - Dome: up in five minutes\n  - Tunnel\nrecommend: Dome\n```';
const TRIP = `---\nsummary: Where we go.\n---\n\nWe leave on **Friday**.\n\n## Which tent?\n\n${TENT}\n\nWe pack on Thursday.\n`;

const box = async (part: Locator) => (await part.boundingBox())!;
const opacity = (part: Locator) => part.evaluate((element) => getComputedStyle(element).opacity);

test.describe('A code block’s copy', () => {
  test('stands at the block’s top right under the mouse or with the focus, and copies its source without the newline that ends it', async ({
    context,
    page,
    people,
    projects,
    timeline,
  }) => {
    await allowClipboard(context);
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Code'), members: [me.handle!] });
    const action = await projects.place(id, { kind: 'action', title: 'Light the hall', text: ACTION });
    await timeline.open(id);
    const item = timeline.item(action);
    const code = item.text.locator('pre');

    await expect(item.codeCopies).toHaveCount(1);
    // The block ends its part, before the ask, flush as any part's last line does.
    expect(await item.text.locator('.code-block').evaluate((element) => getComputedStyle(element).marginBottom)).toBe('0px');
    const button = item.codeCopies.first();
    await page.mouse.move(0, 0);
    expect(await opacity(button)).toBe('0');
    await code.hover();
    expect(await opacity(button)).toBe('1');
    const [block, at] = await Promise.all([box(code), box(button)]);
    expect(at.y - block.y).toBeCloseTo(4, 0);
    expect(block.x + block.width - (at.x + at.width)).toBeCloseTo(4, 0);

    await button.click();
    await expectCopied(page, button, 'Code copied');
    expect(await copied(page)).toBe(COMMAND);

    // The keyboard's focus shows it with the mouse away, after the head's controls.
    await expect(button).toHaveAttribute('data-copy-state', 'idle');
    await page.mouse.move(0, 0);
    await item.copy.focus();
    expect(await opacity(button)).toBe('0');
    await page.keyboard.press('Tab');
    await expect(button).toBeFocused();
    expect(await opacity(button)).toBe('1');
  });
});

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
