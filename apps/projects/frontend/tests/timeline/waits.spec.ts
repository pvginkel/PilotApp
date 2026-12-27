/**
 * The brain's waits on the timeline (F27), live: a card's State change adds its firing to the open
 * card wait, Pilot's turn while its run is to run or runs, *left open* once the run's turn ended with
 * the wait open, its run Pilot's job in the card's head (F59.1); Pilot's close makes it its line, with
 * the note (F27.4); and a press on the head's button records the person's request, which fires the
 * wait, the button disabled while Pilot is checking (F27.3). What a wait shows, a card wait's and a
 * timed wait's, open, fired and done, and its button are src/components/timeline/wait.browser.test.tsx's,
 * a due time's words src/lib/utils/time-format.test.ts's, and a done one's menu on a phone
 * src/components/timeline/item-line-phone.touch.test.tsx's (F13.9).
 */

import { test, expect } from '../support/fixtures';
import { makeUnique, makeUniqueToken } from '../support/helpers';
import { sessionLogAddress } from '../support/page-objects/session-log-page';

// The browser's time zone, which every time on the timeline is shown in.
const ZONE = 'Europe/Amsterdam';
test.use({ timezoneId: ZONE });

const CLOCK = '\\d\\d:\\d\\d';
const NOTE = 'The card read Done at 09:40; the rollout goes on';

/** A tracker's project key of the spec's own, so that no other spec's wait watches its cards. */
const keyOf = () => `W${makeUniqueToken(6).toUpperCase()}`;

test.describe('A card wait', () => {
  test('shows its cards and the states it waits for; a State change of one of its cards adds its firing live, Pilot’s turn, its run Pilot’s job in the head, then left open once its run’s turn ended; Pilot’s close makes it its line, with the note', { tag: ['@core', '@live'] }, async ({
    people,
    projects,
    timeline,
    waits,
    chats,
    controller,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Rollout'), members: [me.handle!] });
    const key = keyOf();
    const wait = await waits.add(id, {
      kind: 'card_wait',
      title: 'The night shift takes the cards',
      cards: [`${key}-1`, `${key}-4`],
      states: ['Done', "Won't fix"],
    });
    await timeline.open(id);
    const item = timeline.item(wait);

    await expect(item.wait.on).toHaveText(`${key}-1, ${key}-4 → Done or Won't fix`);
    await expect(item.wait.firings).toHaveCount(0);
    await expect(item.wait.request).toBeEnabled();

    expect(await waits.transition({ card: `${key}-4`, from: 'In Progress', to: 'Done', by: 'pieter' })).toBe(1);
    await expect(item.wait.firings).toHaveText([new RegExp(`^${key}-4 → Done · ${CLOCK} · Pilot’s turn$`)]);
    await expect(item.wait.request).toBeDisabled();

    // Its run is Pilot's job in the card's head, live: while it runs, then its ended mark (F59.1).
    const opened = await chats.opening(id);
    const run = await waits.run(wait);
    const session = await opened();
    const job = item.head.getByTestId('timeline.job');
    await expect(job).toHaveAttribute('data-form', 'running');
    await expect(job).toHaveAttribute('href', sessionLogAddress(id, run));
    await controller.finish(chats.store, session);
    await expect(job).toHaveAttribute('data-form', 'ended');
    await expect(item.wait.firings).toHaveText([new RegExp(`^${key}-4 → Done · ${CLOCK} · left open$`)]);
    await expect(item.wait.request).toBeEnabled();

    await waits.close(wait, NOTE);
    await expect(item.root).toHaveAttribute('data-state', 'done');
    await expect(item.wait.note).toHaveText(NOTE);
  });
});

test.describe('The request’s button', () => {
  test('records the person’s request at a press, Pilot checking until the run it fired ends', { tag: '@wire' }, async ({
    people,
    projects,
    timeline,
    waits,
    chats,
    controller,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Checked'), members: [me.handle!] });
    const wait = await waits.add(id, { kind: 'card_wait', title: 'The card is done', cards: [`${keyOf()}-7`], states: ['Done'] });
    await timeline.open(id);
    const item = timeline.item(wait);
    const { request, firings } = item.wait;

    await request.click();
    await expect(firings).toHaveText([new RegExp(`^Check requested by ${me.handle} · ${CLOCK} · Pilot’s turn$`)]);
    await expect(request).toBeDisabled();
    await expect(request).toHaveAttribute('title', 'Pilot is checking');

    const opened = await chats.opening(id);
    await waits.run(wait);
    const session = await opened();
    await expect(request).toHaveAttribute('title', 'Pilot is checking');
    await controller.finish(chats.store, session);
    await expect(firings).toHaveText([new RegExp(`^Check requested by ${me.handle} · ${CLOCK} · left open$`)]);
    await expect(request).toBeEnabled();
  });
});
