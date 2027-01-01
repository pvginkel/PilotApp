/**
 * Back from another page to one of Pilot's that the browser kept whole, with the real shell and the tests' tiny app: the
 * app's page was kept in its frame, and stands there at once as it was left. Its `pagehide` is no going of its own
 * (src/components/shell/app-frame.tsx), since it never connects anew.
 *
 * Run in Chromium's full build, which keeps pages while headless too, without the argument by which Playwright has it keep
 * none, and on a production build alone: the dev server's web socket keeps a page from being kept.
 */

import { expect, test } from '../support/fixtures';
import { FramesPage } from '../support/page-objects/frames-page';
import { HAS_SHARED_WORKER, NEEDS_SHARED_WORKER } from '../support/shared-worker';

test.use({ channel: 'chromium', launchOptions: { ignoreDefaultArgs: ['--disable-back-forward-cache'] } });

test('Back brings the app at once, with the words that were typed in it', { tag: ['@preview', '@platform'] }, async ({ page, context, people, shell, apps, device, _serviceManager }) => {
  test.skip(!HAS_SHARED_WORKER, NEEDS_SHARED_WORKER);
  await people.signIn();
  // Another tab has the stream's worker too, without which the browser keeps no page that shares it.
  const other = await context.newPage();
  await other.goto('/harbour');
  await expect(new FramesPage(other, _serviceManager.app.tinySiteUrl).harbour.stream).toHaveText('the stream stands');
  await shell.open('/harbour/ships/7');
  await apps.areAt('harbour', '/harbour/ships/7');
  await expect(apps.harbour.stream).toHaveText('the stream stands');
  // It keeps none either that a service worker takes over while it is kept.
  await device.controlled();
  await apps.harbour.words.fill('Rain at noon');
  await page.evaluate(() => {
    window.addEventListener('pageshow', ({ persisted }) => void (document.documentElement.dataset.kept = String(persisted)));
  });

  await page.goto('/logo.png');
  // No load comes of it, for which page.goBack() would wait.
  await page.evaluate(() => history.back());
  await expect(page.locator('html')).toHaveAttribute('data-kept', 'true');

  // Playwright has lost the frame by then, so the page is asked what is in it.
  const harbour = await apps.harbour.element.evaluate((frame: HTMLIFrameElement) => ({
    visibility: getComputedStyle(frame).visibility,
    words: frame.contentDocument!.querySelector<HTMLInputElement>('[data-testid="tiny.words"]')!.value,
  }));
  expect(harbour).toEqual({ visibility: 'visible', words: 'Rain at noon' });
  await expect(page).toHaveURL('/harbour/ships/7');
});
