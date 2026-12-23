/**
 * Chat's list of chats off a phone (F178.1, F178.2), against chats made through Chat's own routes,
 * their replies played on the fake: the list at the conversation's left on the side's tint, its
 * head's find field, New chat and KubeCoder's icon scrolling away with the rows; a row's status
 * mark, title, unread dot, people, line and time; the rows newest first, twenty at a time, "<n>
 * more", the server's find over every chat, its line of no match and Esc; the list following, with
 * no reload, a chat another person starts, a message, a reply's end, a title and a rename; nothing
 * in the rows' place while the first read is under way, "The chats did not load." while a read
 * fails, and a read again as the window regains the focus.
 *
 * The worker's backend holds every chat its earlier specs made, everyone's, so a spec names its
 * chats uniquely and reads the rows it made, which stand first, being the newest.
 */

import type { Locator } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { expectConsoleError, makeUnique, waitForListLoading } from '../support/helpers';
import { slowNetwork } from '../support/network';

/** A unique stem for a spec's environments' ids and names, lower-case. */
const stem = () => makeUnique('env').toLowerCase();

/** The box of `locator`, in the window's pixels. */
const box = async (locator: Locator) => (await locator.boundingBox())!;

test.describe("Chat's list", () => {
  test("stands at the conversation's left on the side's tint, the find field, New chat and KubeCoder's icon at its head", async ({
    people,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    await chatScreen.open();
    const list = chatScreen.list;

    // The side column's width, on the side's tint, the conversation's column beside it.
    await expect(list.root).toBeVisible();
    const width = await page.evaluate(() => parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--tabs')));
    const [pane, column] = [await box(list.root), await box(chatScreen.conversation)];
    expect(pane.x).toBe(0);
    expect(pane.width).toBe(width);
    expect(column.x).toBe(pane.x + pane.width);
    const side = await chatScreen.head.evaluate((head) => getComputedStyle(head).backgroundColor);
    await expect(list.root).toHaveCSS('background-color', side);

    // Its head: the find field, then New chat and KubeCoder's icon, 4 px apart.
    await expect(list.find).toHaveAttribute('placeholder', 'Find a chat');
    await expect(list.find).toHaveAttribute('aria-label', 'Find a chat');
    await expect(list.newChat).toHaveAttribute('title', 'New chat');
    await expect(list.envs).toHaveAttribute('title', 'Environments');
    const [find, newChat, icon] = [await box(list.find), await box(list.newChat), await box(list.envs)];
    expect(newChat.x).toBeGreaterThan(find.x + find.width);
    expect(icon.x - (newChat.x + newChat.width)).toBe(4);
    // The page's head keeps "New chat" and the pick's line alone.
    await expect(chatScreen.head.getByRole('button')).toHaveCount(0);
  });

  test("a row: the status mark, the title cut with its tooltip, the unread dot, its people, and under the title where it runs and the time", { tag: '@core' }, async ({
    people,
    controller,
    chatScreen,
    standaloneChats,
    deploymentSse,
  }) => {
    await people.signIn({ name: 'Riley Invented' });
    const env = stem();
    await controller.addEnvironment(env, 'example/Camp', { name: `${env}-name` });
    const words = `${makeUnique('Where')} is the tent that we packed for the long trip up the mountain last summer?`;
    const pilot = await standaloneChats.pilot(makeUnique('Is the stove packed?'));
    const mine = await standaloneChats.inEnvironment(env, '/work/Camp', words);
    await chatScreen.open();
    await deploymentSse.ensureConnected();
    const list = chatScreen.list;
    const part = (part: string) => list.part(mine.chat.id, part);

    // Newest first.
    expect((await list.ids()).slice(0, 2)).toEqual([mine.chat.id, pilot.chat.id]);

    // Running while Claude answers: the filled dot in the success colour, pulsing.
    await expect(part('mark')).toHaveAttribute('title', 'Running');
    await expect(part('mark')).toHaveAttribute('aria-label', 'Running');
    await expect(part('mark')).toHaveClass(/\banswering\b/);
    await expect(part('mark')).toHaveCSS('animation-name', 'live-pulse');

    // The title on one line, cut, the whole title its tooltip.
    await expect(part('title')).toHaveText(words);
    await expect(part('title')).toHaveAttribute('title', words);
    expect(await part('title').evaluate((title) => title.scrollWidth > title.clientWidth)).toBe(true);
    expect((await box(part('title'))).height).toBeLessThan(30);

    // Its people: the sender, their name the tooltip.
    await expect(part('people').locator('.avatar')).toHaveCount(1);
    await expect(part('people').locator('.avatar')).toHaveAttribute('title', 'Riley Invented');
    await expect(part('people').locator('.avatar')).toHaveText('RI');

    // Under the title: the environment and the folder, the two as text the tooltip; Pilot's mark and "Pilot".
    await expect(part('where.env')).toHaveText(`${env}-name`);
    await expect(part('where.folder')).toHaveText('Camp');
    await expect(part('where')).toHaveAttribute('title', `${env}-name · Camp`);
    const title = await box(part('title'));
    expect(Math.abs((await box(part('where.env'))).y - (title.y + title.height))).toBeLessThan(8);
    await expect(list.part(pilot.chat.id, 'where.pilot')).toHaveText('Pilot');
    await expect(list.part(pilot.chat.id, 'where')).toHaveAttribute('title', 'Pilot');
    await expect(list.part(pilot.chat.id, 'where.env')).toHaveCount(0);

    // The time of its last message: the clock today, the full stamp its tooltip.
    await expect(part('time')).toHaveText(/^\d{2}:\d{2}$/);
    await expect(part('time')).toHaveAttribute('title', new RegExp(`${new Date().getFullYear()}`));
    await expect(part('unread')).toHaveCount(0);

    // The reply's end: running still, no longer pulsing, the dot for a reply not seen.
    await controller.finish(env, mine.session, 'success', 'By the door.');
    await expect(part('mark')).not.toHaveClass(/\banswering\b/);
    await expect(part('mark')).toHaveAttribute('title', 'Running');
    await expect(part('unread')).toBeVisible();
    await expect(part('unread')).toHaveAttribute('aria-label', 'Unread reply');

    // Stopped: the square's outline, muted.
    await standaloneChats.close(mine.chat.id);
    await expect(part('mark')).toHaveAttribute('title', 'Stopped');
    await expect(part('mark')).toHaveClass(/\bstopped\b/);
  });

  test("a row's time on a later day: the weekday within the week, the day and the month beyond, the full stamp its tooltip", async ({
    people,
    chatScreen,
    standaloneChats,
    page,
  }) => {
    await people.signIn();
    const { chat } = await standaloneChats.pilot(makeUnique('Is the stove packed?'));
    // The page's clock runs from now, for the spec to put it forward to a later day.
    await page.clock.install();
    await chatScreen.open();
    const time = chatScreen.list.part(chat.id, 'time');
    await expect(time).toBeVisible();
    const at = (await time.getAttribute('datetime'))!;
    const full = (await time.getAttribute('title'))!;

    // The last message's weekday, and its day and month, in the browser's words.
    const { weekday, day } = await page.evaluate((at) => {
      const sent = new Date(at);
      return {
        weekday: new Intl.DateTimeFormat('en-GB', { weekday: 'short' }).format(sent),
        day: new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short' }).format(sent),
      };
    }, at);
    /** How long from the page's now to noon `days` days after the last message's day, by the browser's calendar. */
    const toNoon = (days: number) =>
      page.evaluate(
        ({ at, days }) => {
          const sent = new Date(at);
          // eslint-disable-next-line no-restricted-properties -- The page's own clock, read to put it forward.
          return new Date(sent.getFullYear(), sent.getMonth(), sent.getDate() + days, 12).getTime() - Date.now();
        },
        { at, days },
      );

    // The next day and the sixth after the message's: the weekday; the seventh: the day and the month.
    for (const [days, words] of [
      [1, weekday],
      [6, weekday],
      [7, day],
    ] as const) {
      await page.clock.fastForward(await toNoon(days));
      await expect(time).toHaveText(words);
      await expect(time).toHaveAttribute('title', full);
    }
  });

  test('newest first, twenty at a time, "<n> more" showing the next twenty; the find over every chat, paged alike; no match; Esc clears it', async ({
    people,
    controller,
    chats,
    chatScreen,
    standaloneChats,
    page,
  }) => {
    await people.signIn();
    const token = makeUnique('Page');
    const env = stem();
    const repo = makeUnique('Repo');
    await controller.addEnvironment(env, `example/${repo}`, { name: `${env}-camp` });
    const camp = await standaloneChats.inEnvironment(env, '/work/Camp', makeUnique('Tents'));
    await chats.stock();
    const ids: string[] = [];
    for (let n = 1; n <= 21; n++) ids.push((await standaloneChats.post({ kind: 'pilot', words: `${token} chat ${n}` })).id);
    const newest = [...ids].reverse();

    await chatScreen.open();
    const list = chatScreen.list;
    await expect(list.rows).toHaveCount(20);
    expect(await list.ids()).toEqual(newest.slice(0, 20));
    await expect(list.more).toHaveText(/^\d+ more$/);

    // The head scrolls away with the rows.
    await expect(list.find).toBeInViewport();
    await list.rows.last().scrollIntoViewIfNeeded();
    await expect(list.find).not.toBeInViewport();
    await list.find.scrollIntoViewIfNeeded();

    // The find, paged alike.
    await list.find.fill(token.toLowerCase());
    await expect(list.more).toHaveText('1 more');
    expect(await list.ids()).toEqual(newest.slice(0, 20));
    await list.more.click();
    await expect(list.rows).toHaveCount(21);
    expect(await list.ids()).toEqual(newest);
    await expect(list.more).toHaveCount(0);

    // A text no chat holds.
    await list.find.fill(`${token}-none`);
    await expect(list.none).toHaveText(`No chat matches “${token}-none”`);
    await expect(list.rows).toHaveCount(0);

    // The environment's repository and name; "Pilot" for a chat with Pilot.
    await list.find.fill(repo.toLowerCase());
    await expect(list.rows).toHaveCount(1);
    expect(await list.ids()).toEqual([camp.chat.id]);
    await list.find.fill(`${env}-camp`);
    await expect(list.rows).toHaveCount(1);
    expect(await list.ids()).toEqual([camp.chat.id]);
    await list.find.fill('pilot');
    await expect.poll(() => list.ids().then((listed) => listed[0])).toBe(newest[0]);
    expect(await list.ids()).not.toContain(camp.chat.id);

    // Esc clears it: every chat, from its first page.
    await list.find.press('Escape');
    await expect(list.find).toHaveValue('');
    await expect(list.find).toBeFocused();
    await expect.poll(() => list.ids().then((listed) => listed.slice(0, 20))).toEqual(newest.slice(0, 20));
    await expect(list.rows).toHaveCount(20);
    await page.keyboard.press('Escape');
    await expect(list.find).toHaveValue('');
  });

  test('follows with no reload a chat another person starts, a message, a reply’s end, a title and a rename', async ({
    people,
    controller,
    chats,
    chatScreen,
    standaloneChats,
    deploymentSse,
  }) => {
    await people.signIn({ name: 'Riley Invented' });
    const env = stem();
    await controller.addEnvironment(env, 'example/Camp', { name: `${env}-name` });
    await chatScreen.open();
    await deploymentSse.ensureConnected();
    const list = chatScreen.list;
    const first = () => list.ids().then((listed) => listed[0]);

    // Another person's chat: first, theirs alone, with no dot for someone not in it.
    const other = await chats.other('Morgan Invented', makeUnique('m', 8));
    const theirs = await standaloneChats.pilot(makeUnique('Is the stove packed?'), other);
    await expect.poll(first).toBe(theirs.chat.id);
    await expect(list.part(theirs.chat.id, 'people').locator('.avatar')).toHaveAttribute('title', 'Morgan Invented');
    await expect(list.part(theirs.chat.id, 'mark')).toHaveClass(/\banswering\b/);

    // One of mine, first then.
    const mine = await standaloneChats.inEnvironment(env, '/work/Camp', makeUnique('Where is the tent?'));
    await expect.poll(first).toBe(mine.chat.id);

    // A reply's end, with the title KubeCoder reports for it.
    const titled = makeUnique('The tent');
    await controller.title(env, mine.session, titled);
    await controller.finish(env, mine.session, 'success', 'By the door.');
    await expect(list.part(mine.chat.id, 'title')).toHaveText(titled);
    await expect(list.part(mine.chat.id, 'mark')).not.toHaveClass(/\banswering\b/);
    await expect(list.part(mine.chat.id, 'unread')).toBeVisible();
    await expect(list.part(theirs.chat.id, 'unread')).toHaveCount(0);

    // A message to theirs puts it first, its people the two in the order of their first message.
    await controller.finish(chats.store, theirs.session, 'success', 'It is.');
    await expect(list.part(theirs.chat.id, 'mark')).not.toHaveClass(/\banswering\b/);
    await standaloneChats.send(theirs.chat.id, 'And the matches?');
    await expect.poll(first).toBe(theirs.chat.id);
    await expect(list.part(theirs.chat.id, 'people').locator('.avatar')).toHaveText(['MI', 'RI']);

    // A stopped chat takes a message, which resumes it.
    await standaloneChats.close(mine.chat.id);
    await expect(list.part(mine.chat.id, 'mark')).toHaveAttribute('title', 'Stopped');
    await standaloneChats.send(mine.chat.id, 'And the pegs?');
    await expect.poll(first).toBe(mine.chat.id);
    await expect(list.part(mine.chat.id, 'mark')).toHaveAttribute('title', 'Running');

    // The environment renamed.
    await controller.rename(env, `${env}-renamed`);
    await expect(list.part(mine.chat.id, 'where.env')).toHaveText(`${env}-renamed`);
    await expect(list.part(mine.chat.id, 'where')).toHaveAttribute('title', `${env}-renamed · Camp`);
  });

  test('stands empty while its first read is under way', async ({ people, standaloneChats, chatScreen, shell, page }) => {
    await people.signIn();
    const made = await standaloneChats.pilot(makeUnique('Is the stove packed?'));
    await page.goto('/');
    await expect(shell.topBar).toBeVisible();
    // The dev server serves Chat's code module by module, each slowed below, past the wait for
    // the list; loaded first, only the list's read is slow. The preview's build has it in one file.
    if (process.env.PLAYWRIGHT_PREVIEW_MODE !== 'true') {
      await page.evaluate(async (module) => {
        await import(module);
      }, '/src/components/chats/chat-screen.tsx');
    }

    const restore = await slowNetwork(page, 1_000);
    const read = waitForListLoading(page, 'chats.list', 'ready', 30_000);
    await shell.chatTab.click();
    await expect(chatScreen.list.root).toBeVisible();
    await expect(chatScreen.list.rows).toHaveCount(0);
    await expect(chatScreen.list.failed).toHaveCount(0);
    await expect(chatScreen.list.none).toHaveCount(0);

    await read;
    await restore();
    await expect.poll(() => chatScreen.list.ids().then((listed) => listed[0])).toBe(made.chat.id);
  });

  test('says “The chats did not load.” while a read fails, and reads again as the window regains the focus', async ({
    people,
    standaloneChats,
    chatScreen,
    page,
  }) => {
    const subject = makeUnique('subject');
    await people.signIn({ subject });
    const made = await standaloneChats.pilot(makeUnique('Is the stove packed?'));
    await chatScreen.open();
    await expect(chatScreen.list.row(made.chat.id)).toBeVisible();

    // The browser's session now lacks the editor role, and the API refuses the list's next read.
    await expectConsoleError(page, /403/);
    await people.withoutRole({ subject });
    await chatScreen.refocus();
    await expect(chatScreen.list.failed).toHaveText('The chats did not load.');
    await expect(chatScreen.list.rows).toHaveCount(0);

    await people.firstSignIn({ subject });
    await chatScreen.refocus();
    await expect(chatScreen.list.failed).toHaveCount(0);
    await expect(chatScreen.list.row(made.chat.id)).toBeVisible();
  });
});
