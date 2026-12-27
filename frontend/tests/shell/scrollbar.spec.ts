/**
 * A pane's drawn scrollbar (P-269, D5) as the app's panes have it: on every pane that scrolls a page's
 * content the browser's own bar hidden and a drawn one beside it, a code block and a text field keeping
 * the browser's; and on a phone the timeline panning under a finger on its bar (P-378 §18). Its place,
 * its thumb and the mouse's and the keyboard's hold on it are scroll-bar.browser.test.tsx's, and what
 * else a finger finds of it scroll-bar.touch.test.tsx's.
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
  test('off a phone draws its bar, with no gutter: the timeline, the side column, the panel’s tabs and its chat, a document’s tab, the session log, the plan popover and the profile page; a code block and a text field keep the browser’s', { tag: '@flow' }, async ({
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

  test('every pane that scrolls a page’s content draws its bar: the home’s list, the timeline, the plan page and a view', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    shell,
    timeline,
    phoneTabs,
    overlay,
  }) => {
    const me = await people.signIn();
    const id = await longProject(projects, me.handle!);
    const document = await projects.place(id, { kind: 'document', title: 'Packing', text: 'Pack the tent.\n' });
    await page.goto('/');
    await expectDrawnBar(shell.homeList);

    await timeline.open(id);
    await expectDrawnBar(timeline.root);
    // A finger on its thumb pans the timeline, down from its end, where a drag would keep it there.
    await expect.poll(() => timeline.fromEnd()).toBeLessThan(2);
    const end = await timeline.scrollTop();
    await barOf(page, timeline).touchDrag(await page.context().newCDPSession(page), 60);
    await expect.poll(() => timeline.scrollTop()).toBeLessThan(end - 30);
    await phoneTabs.tab('plan').click();
    await expectDrawnBar(page.getByTestId('project.plan-page'));
    await overlay.open(id, document);
    await expectDrawnBar(overlay.body);
  });
});
