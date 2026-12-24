/**
 * A pane's drawn scrollbar (P-269, D5) as the app's panes have it, and as a finger finds it: on every
 * pane that scrolls a page's content the browser's own bar hidden and a drawn one beside it, a code
 * block and a text field keeping the browser's; and on a phone shown under a finger's scroll and
 * taking no touch (P-378 §18). Its place, its thumb and the mouse's and the keyboard's hold on it are
 * scroll-bar.browser.test.tsx's.
 */

import type { Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import type { Projects } from '../support/projects';
import { DrawnBar, expectDrawnBar } from '../support/scroll-bar';
import type { TimelinePage } from '../support/page-objects/timeline-page';

const NOTICE = 'A notice that takes\n\na few lines\n\nof the timeline.\n';

/** A project whose timeline is some three times as tall as the page. */
async function longProject(projects: Projects, member: string): Promise<string> {
  const id = await projects.makeWithSession({ name: makeUnique('Scroll'), members: [member] });
  for (let index = 0; index < 12; index += 1) {
    await projects.place(id, { kind: 'notice', title: `Notice ${index + 1}`, text: NOTICE });
  }
  return id;
}

const barOf = (page: Page, timeline: TimelinePage) => new DrawnBar(page, timeline.root, 'timeline.scrollbar');

test.describe('Every pane that scrolls a page’s content', () => {
  test('off a phone draws its bar, with no gutter: the timeline, the side column, the panel’s tabs and its chat, a document’s tab, the session log, the plan popover and the profile page; a code block and a text field keep the browser’s', async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    sessionLog,
    panel,
    chat,
    shell,
    projectHead,
    profile,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({
      name: makeUnique('Panes'),
      members: [me.handle!],
      tasks: [{ id: 'a', title: 'Step a', status: 'in_progress', notes: [] }],
    });
    const notice = await projects.place(id, { kind: 'notice', title: 'Code', text: '```\nmake check\n```\n' });
    const document = await projects.place(id, { kind: 'document', title: 'Packing', text: 'Pack the tent.\n' });
    await timeline.open(id);

    await expectDrawnBar(timeline.root);
    await expectDrawnBar(shell.side.locator('.tabs-view'));
    await expectDrawnBar(chat.body);
    await expect(chat.field).toHaveCSS('scrollbar-width', 'thin');
    await expect(timeline.item(notice).root.locator('pre')).toHaveCSS('scrollbar-width', 'thin');
    await panel.documentsTab.click();
    await expectDrawnBar(panel.body);
    await projectHead.step.click();
    await expect(projectHead.plan).toBeVisible();
    await expectDrawnBar(projectHead.planBody);
    await page.keyboard.press('Escape');

    await overlay.open(id, document);
    await expectDrawnBar(overlay.body);

    const work = await projects.startWork(id, { title: 'Survey', brief: 'Survey the stylesheets.', cwd: '/work/Example' });
    await sessionLog.open(id, work);
    await expectDrawnBar(sessionLog.body);

    await page.goto('/profile');
    await expect(profile.heading).toBeVisible();
    await expectDrawnBar(profile.root);
  });
});

test.describe('On a phone’s Chrome', () => {
  test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });

  test('every pane that scrolls a page’s content draws its bar: the home’s list, the timeline, the plan page and a view', async ({
    page,
    people,
    projects,
    shell,
    timeline,
    phoneTabs,
    overlay,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Phone'), members: [me.handle!] });
    const document = await projects.place(id, { kind: 'document', title: 'Packing', text: 'Pack the tent.\n' });
    await page.goto('/');
    await expectDrawnBar(shell.homeList);

    await timeline.open(id);
    await expectDrawnBar(timeline.root);
    await phoneTabs.tab('plan').click();
    await expectDrawnBar(page.getByTestId('project.plan-page'));
    await overlay.open(id, document);
    await expectDrawnBar(overlay.body);
  });

  test('shows on a touch scroll alone, never under a tap, and takes no touch: a finger on its thumb or its track pans the timeline, at rest or just after a scroll, and an edge swipe neither pages nor drags; the mouse takes it back', async ({
    page,
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    await timeline.open(await longProject(projects, me.handle!));
    await expect.poll(() => timeline.fromEnd()).toBeLessThan(2);
    const bar = barOf(page, timeline);
    await expect(bar.root).toHaveCSS('opacity', '0');
    // A coarse pointer first: out of the hit test before any touch.
    await expect(bar.root).toHaveAttribute('data-touch', '');

    const text = (await timeline.items.last().getByText('a few lines').boundingBox())!;
    await page.touchscreen.tap(text.x + 4, text.y + text.height / 2);
    await expect(bar.root).not.toHaveAttribute('data-scrolled');
    await expect(bar.root).toHaveCSS('opacity', '0');

    const cdp = await page.context().newCDPSession(page);
    const touchMove = async (from: { x: number; y: number }, by: { x: number; y: number }) => {
      await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [from] });
      for (let step = 1; step <= 10; step += 1) {
        await cdp.send('Input.dispatchTouchEvent', {
          type: 'touchMove',
          touchPoints: [{ x: from.x + (by.x * step) / 10, y: from.y + (by.y * step) / 10 }],
        });
      }
      await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
    };
    await timeline.root.evaluate((feed) => {
      feed.addEventListener('scrollbar-press', () => (feed.dataset.pressed = ''));
    });

    // A finger pans the timeline down.
    const top = await timeline.scrollTop();
    await touchMove({ x: text.x + 4, y: text.y - 200 }, { x: 0, y: 300 });
    await expect.poll(() => timeline.scrollTop()).toBeLessThan(top);
    await expect(bar.root).toHaveAttribute('data-scrolled', '');
    await expect(bar.root).toHaveCSS('opacity', '1');
    // While it shows from the scroll, a finger on its thumb pans the timeline as anywhere else: up,
    // towards the end, where a drag would have scrolled it back.
    const panned = await timeline.scrollTop();
    await bar.touchDrag(cdp, -60);
    await expect.poll(() => timeline.scrollTop()).toBeGreaterThan(panned);

    // Just after a scroll, and at rest, a tap on its track above the thumb pages nothing, and a
    // swipe in from the window's edge over it neither pages nor drags.
    await expect(bar.root).not.toHaveAttribute('data-scrolled');
    await timeline.root.evaluate((feed) => (feed.scrollTop = (feed.scrollHeight - feed.clientHeight) / 2));
    await expect(bar.root).toHaveAttribute('data-scrolled', '');
    const still = await timeline.scrollTop();
    const { bar: track, thumb } = await bar.geometry();
    expect(thumb.y - track.y).toBeGreaterThan(40);
    const above = { x: track.x + track.width / 2, y: (track.y + thumb.y) / 2 };
    for (const shown of [true, false]) {
      await expect(bar.root).toHaveCSS('opacity', shown ? '1' : '0');
      await page.touchscreen.tap(above.x, above.y);
      await touchMove({ x: track.x + track.width - 1, y: above.y }, { x: -120, y: 0 });
      expect(await timeline.scrollTop()).toBeCloseTo(still, 0);
    }
    // No touch was the bar's.
    await expect(timeline.root).not.toHaveAttribute('data-pressed');

    // The mouse takes it back: shown by a scroll, a press on its track pages.
    await page.mouse.move(above.x, above.y);
    await expect(bar.root).not.toHaveAttribute('data-touch');
    await timeline.root.evaluate((feed) => feed.scrollBy({ top: -1 }));
    await expect(bar.root).toHaveAttribute('data-scrolled', '');
    await page.mouse.click(above.x, above.y);
    await expect(timeline.root).toHaveAttribute('data-pressed', '');
    await expect.poll(() => timeline.scrollTop()).toBeLessThan(still - 100);
  });
});
