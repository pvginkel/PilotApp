/**
 * Motion under the reduced-motion setting, which Remote Desktop reports (D2): the toast's slide-in
 * goes instant, while what says that something runs, the loading bar's stretch, keeps moving; under
 * no preference the toast slides. The unit suite has the rest: the switch's knob and a smooth scroll
 * in src/lib/motion.browser.test.tsx, a reply's fades and its chevron, the cue's dots and a running
 * call's spinner in src/components/chat/reply.browser.test.tsx, an item's flash in
 * src/components/timeline/item.browser.test.tsx and a run's pulse in work.browser.test.tsx beside
 * it. The suite's pages reduce motion (fixtures-infrastructure.ts), so the test here sets the
 * setting itself, both ways.
 */

import type { Locator, Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { slowNetwork } from '../support/network';

const reduce = (page: Page, reduced: boolean) => page.emulateMedia({ reducedMotion: reduced ? 'reduce' : 'no-preference' });

/** Whether anything in the element, its pseudo-elements included, runs an animation, a style's or a script's. */
const moving = (locator: Locator) =>
  locator.evaluate((element) => element.getAnimations({ subtree: true }).some((animation) => animation.playState === 'running'));

test.describe('Under reduced motion', () => {
  test('a toast stands at once, while the loading bar’s stretch keeps moving; under no preference the toast slides in', async ({
    page,
    people,
    projects,
    projectList,
    projectHead,
    timeline,
    shell,
  }) => {
    const me = await people.signIn();
    const a = makeUnique('A');
    const aId = await projects.makeWithSession({ name: a, members: [me.handle!] });
    const b = makeUnique('B');
    await projects.makeWithSession({ name: b, members: [me.handle!] });
    await timeline.open(aId);

    const toast = async (message: string) => {
      await page.evaluate((words) => {
        window.dispatchEvent(new CustomEvent('app:testing:show-exception', { detail: { message: words, error: new Error(words) } }));
      }, message);
      const item = page.getByTestId('app-shell.toast.item').filter({ hasText: message });
      await expect(item).toBeVisible();
      return item;
    };
    const still = await toast('Standing');
    await expect(still).toHaveCSS('animation-duration', '0s');
    await expect(still).toHaveCSS('transition-duration', '0s');
    await reduce(page, false);
    const sliding = await toast('Sliding');
    await expect(sliding).toHaveCSS('animation-duration', '0.15s');
    await expect(sliding).toHaveCSS('transition-duration', '0.15s');

    await reduce(page, true);
    const restore = await slowNetwork(page, 800);
    await projectList.tab(b).click();
    await expect(shell.loading).toBeVisible();
    expect(await shell.loading.evaluate((bar) => getComputedStyle(bar, '::before').animationDuration)).toBe('1.2s');
    expect(await moving(shell.loading)).toBe(true);
    await expect(projectHead.name).toHaveText(b);
    await restore();
  });
});
