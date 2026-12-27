/**
 * An action answered inline (F21): its Done saves what was pasted back as its note, and its done
 * line says that alone (F21.1, F21.5). Its options, Other, the choice of a one-ask item, how an
 * answer reads in its block and a done one's controls are
 * src/components/timeline/block-action.browser.test.tsx's.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';

const ACTION = 'Plug the lamp in.\n\n```action id=A1\n```\n';

test.describe('An action without options', () => {
  test('Done saves what was pasted back, as typed, as its note', { tag: ['@core', '@wire'] }, async ({ people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Action'), members: [me.handle!] });
    const action = await projects.place(id, { kind: 'action', title: 'Plug it in', text: ACTION });
    await timeline.open(id);
    const item = timeline.item(action);
    const { block } = item;

    await block.paste.pressSequentially('Key stored');
    await block.paste.press('Enter');
    await block.paste.pressSequentially('under kv/camp');
    await block.done.click();
    await expect(item.root).toHaveAttribute('data-state', 'done');
    // A Done says only what was pasted back.
    await expect(item.said).toHaveText('Key stored under kv/camp');
    const marked = await projects.block(id, action);
    expect(marked).toMatchObject({ answer: null, note: 'Key stored\nunder kv/camp', by: { kind: 'person', handle: me.handle } });
    expect(marked.done).not.toBeNull();
  });
});
