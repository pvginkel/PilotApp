/**
 * A page's beat and the server's answers to it (F147; DB 312): its first names the project it shows,
 * by its id, the next goes at once when that changes, naming none behind another screen (F160.5,
 * F175.3); hidden it sends its away, and a page the server ended beats afresh. When it beats, and what
 * it shows, is src/hooks/use-app-page.browser.test.tsx's, and which project an address names
 * src/hooks/use-project-address.test.ts's. The page's clock is the spec's; its input waits for the
 * page to hear it (`shell.listening()`).
 */

import type { Page, Request, Response } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';

const PAGES = '/api/projects/ui/people/self/app-pages';

function pathOf(request: Request): string {
  return new URL(request.url()).pathname;
}

/** The page's next first beat, answered. */
function firstBeat(page: Page): Promise<Response> {
  return page.waitForResponse((response) => response.request().method() === 'POST' && pathOf(response.request()) === PAGES);
}

/** The page's next beat after its first, answered. */
function nextBeat(page: Page, id: string): Promise<Response> {
  return page.waitForResponse((response) => response.request().method() === 'PUT' && pathOf(response.request()) === `${PAGES}/${id}`);
}

/** The page's next beat after its first that names `project`, or none, answered. */
function nextBeatOf(page: Page, id: string, project: string | null): Promise<Response> {
  return page.waitForResponse(
    (response) =>
      response.request().method() === 'PUT' &&
      pathOf(response.request()) === `${PAGES}/${id}` &&
      (response.request().postDataJSON() as { project_id: string | null }).project_id === project,
  );
}

/** The page's away for the page `id`. */
function away(page: Page, id: string): Promise<Request> {
  return page.waitForRequest((request) => request.method() === 'POST' && pathOf(request) === `${PAGES}/${id}/away`);
}

/** The person's input: a pointer moved to a point it has not been at. */
let point = 0;
async function input(page: Page): Promise<void> {
  point += 1;
  await page.mouse.move(100 + point, 100 + point);
}

/** The page's id, as its first beat's answer gives it. */
async function idOf(response: Response): Promise<string> {
  expect(response.status()).toBe(201);
  return ((await response.json()) as { id: string }).id;
}

test.describe("A page's beat", () => {
  test('beats at once when the project it shows changes', { tag: ['@core', '@wire'] }, async ({ page, people, projects, projectList, shell }) => {
    const me = await people.signIn();
    const here = await projects.make({ name: makeUnique('Here'), members: [me.handle!] });
    const thereName = makeUnique('There');
    const there = await projects.make({ name: thereName, members: [me.handle!] });
    await page.clock.install();
    await projectList.open(here);
    const first = firstBeat(page);
    await shell.listening();
    await input(page);
    const opened = await first;
    expect(opened.request().postDataJSON()).toEqual({ project_id: here });
    const id = await idOf(opened);
    const tab = projectList.tab(thereName);
    await expect(tab).toBeVisible();
    // The page's clock stands still from here, so no beat of its thirty seconds comes.
    // eslint-disable-next-line no-restricted-properties -- The page's own clock, read to pause it.
    await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1_000));

    // A beat asked for while the first was in flight goes after it with the project then shown, and
    // may be answered after this; with the clock still, only the change beats the next project.
    const beat = nextBeatOf(page, id, there);
    await tab.click();
    expect((await beat).status()).toBe(204);

    // Behind another screen it shows none.
    const behind = nextBeatOf(page, id, null);
    await shell.chatTab.click();
    expect((await behind).status()).toBe(204);
  });

  test('sends its away as it hides, and beats afresh as it comes back', { tag: '@wire' }, async ({ page, people, shell, device }) => {
    await people.signIn();
    await shell.open('/profile');
    const first = firstBeat(page);
    await shell.listening();
    await input(page);
    const id = await idOf(await first);

    const gone = away(page, id);
    await device.hide();
    await gone;

    const again = firstBeat(page);
    await device.foreground();
    expect(await idOf(await again)).not.toBe(id);
  });

  test('beats afresh once the server has ended its page', { tag: '@wire' }, async ({ page, people, shell, backendUrl }) => {
    await people.signIn();
    await page.clock.install();
    await shell.open('/profile');
    const first = firstBeat(page);
    await shell.listening();
    await input(page);
    const id = await idOf(await first);
    const ended = await page.request.post(`${backendUrl}${PAGES}/${id}/away`);
    expect(ended.status()).toBe(204);

    const refused = nextBeat(page, id);
    const again = firstBeat(page);
    await page.clock.fastForward(30_000);
    expect((await refused).status()).toBe(404);
    expect(await idOf(await again)).not.toBe(id);
  });
});
