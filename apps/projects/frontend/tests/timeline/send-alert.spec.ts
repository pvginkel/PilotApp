/**
 * Pilot's alert on a document (F168.6) through the app: where another open ask has to be answered
 * before the document is sent, it stands at an inline document's top, its button goes to the ask it
 * names, and it goes once that ask's item is done, live. How it is drawn, opened, on a one-ask item
 * and on a phone, is src/components/timeline/send-alert.browser.test.tsx's and
 * send-alert.touch.test.tsx's. None stands on a document that is Pilot's
 * (src/components/overlay/pilot-strip.browser.test.tsx).
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { addressOf } from '../support/page-objects/timeline-page';

const FIELD = '```decision id=D1\noptions:\n  - North field\n  - South field\nrecommend: North field\n```\n';
const GEAR = [
  '## The tent\n',
  '```decision id=D1\noptions:\n  - Rent\n  - Borrow\nrecommend: Rent\n```\n',
  '## The stove\n',
  '```decision id=D2\noptions:\n  - Gas\n  - Spirit\nrecommend: Gas\n```\n',
].join('\n');
const FIRST = 'Answer Which field? first: sending this books the gear for the field it names.';
const ALERT = `Answer **Which field?** first: sending this books the gear for the field it names.\n\nThe rental closes its list on Thursday.`;

test.describe('Pilot’s alert on a document', () => {
  test('stands at an inline document’s top, its button going to the ask it names, and goes, live, once the item of that ask is done', { tag: '@live' }, async ({
    page,
    people,
    projects,
    timeline,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Alerted'), members: [me.handle!] });
    const field = await projects.place(project, { kind: 'decision', title: 'Which field?', text: FIELD });
    const gear = await projects.place(project, { kind: 'document', title: 'The gear', text: `Pack for the weekend.\n\n${GEAR}` });
    await projects.alert(gear, { text: ALERT, awaits: `${field}/D1` });
    await timeline.open(project);
    await deploymentSse.ensureConnected();

    const item = timeline.item(gear);
    expect(await item.document.locator('> *').first().getAttribute('data-testid')).toBe('timeline.item.send-alert');
    await expect(item.alert.text.locator('p').first()).toHaveText(FIRST);
    await expect(item.alert.go).toHaveText('Which field?');
    await expect(item.send).toBeEnabled();
    await item.alert.go.click();
    await expect(page).toHaveURL(await projects.linkAt(addressOf(project, field, 'D1')));

    await projects.answer(field, 'D1', 'South field');
    await expect(timeline.item(field).root).toHaveAttribute('data-state', 'done');
    await expect(item.alert.root).toHaveCount(0);
    await expect(item.blockAt('D1').option('Rent')).toBeVisible();
  });
});
