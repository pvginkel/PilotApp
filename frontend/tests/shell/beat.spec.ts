/**
 * A page's beat (F147; DB 312): while the page is visible and has had a key,
 * a pointer, a touch or a scroll in the last two minutes, it beats every thirty seconds and at once
 * when the project it shows changes, the project whose route it is on, by its id at each of its
 * addresses, none elsewhere and none while the dashboard or Chat shows (F160.5, F175.3); hidden, or two minutes
 * without input, it sends its away, and a page the server ended beats afresh. A person at the
 * handle step beats nothing. The page's clock is the spec's; its input waits for the page
 * to hear it (`shell.listening()`).
 */

import type { Page, Request, Response } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { makeUnique, waitForUiState } from '../support/helpers';
import { projectAddress } from '../support/projects';

const PAGES = '/api/people/self/app-pages';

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

/** Every request the page sends of its beats and its away. */
function sent(page: Page): string[] {
  const requests: string[] = [];
  page.on('request', (request) => {
    if (pathOf(request).startsWith(PAGES)) requests.push(`${request.method()} ${pathOf(request)}`);
  });
  return requests;
}

/** The person's input: a pointer moved to a point it has not been at. */
let point = 0;
async function input(page: Page): Promise<void> {
  point += 1;
  await page.mouse.move(100 + point, 100 + point);
}

/**
 * Stands the page's clock still, a second on: its timers fire only as the spec moves the clock, and
 * whatever they sent shows before the move returns.
 */
async function standStill(page: Page): Promise<void> {
  // eslint-disable-next-line no-restricted-properties -- The page's own clock, read to pause it.
  await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1_000));
}

/** The page's id, as its first beat's answer gives it. */
async function idOf(response: Response): Promise<string> {
  expect(response.status()).toBe(201);
  return ((await response.json()) as { id: string }).id;
}

test.describe("A page's beat", () => {
  test('beats nothing until its person is active in it, then at once, with the project it shows', async ({ page, people, projects, projectList, shell }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Beaten'), members: [me.handle!] });
    await page.clock.install();
    const requests = sent(page);
    await projectList.open(project);

    await page.clock.fastForward(31_000);
    expect(requests).toEqual([]);

    const first = firstBeat(page);
    await shell.listening();
    await input(page);
    expect((await first).request().postDataJSON()).toEqual({ project_id: project });
  });

  test('beats every thirty seconds while its person is active', async ({ page, people, projects, projectList, shell }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Steady'), members: [me.handle!] });
    await page.clock.install();
    await projectList.open(project);
    const first = firstBeat(page);
    await shell.listening();
    await standStill(page);
    await input(page);
    const id = await idOf(await first);
    const requests = sent(page);

    // None at 29 seconds, the next at the thirtieth.
    await page.clock.runFor(29_000);
    expect(requests).toEqual([]);
    const beat = nextBeat(page, id);
    await page.clock.runFor(1_000);
    const answered = await beat;
    expect(answered.status()).toBe(204);
    expect(answered.request().postDataJSON()).toEqual({ project_id: project });
  });

  test('beats at once when the project it shows changes', { tag: '@core' }, async ({ page, people, projects, projectList, shell }) => {
    const me = await people.signIn();
    const here = await projects.make({ name: makeUnique('Here'), members: [me.handle!] });
    const thereName = makeUnique('There');
    const there = await projects.make({ name: thereName, members: [me.handle!] });
    await page.clock.install();
    await projectList.open(here);
    const first = firstBeat(page);
    await shell.listening();
    await input(page);
    const id = await idOf(await first);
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
  });

  for (const form of ['a draft’s name', 'a slug', 'an id'] as const) {
    test(`shows its project by the project’s id at ${form}`, async ({ page, people, projects, shell }) => {
      const me = await people.signIn();
      const { id, folder } =
        form === 'a draft’s name'
          ? await projects.makeDraft({ members: [me.handle!] })
          : { id: await projects.make({ name: makeUnique('Open'), members: [me.handle!] }), folder: null };
      await page.goto(form === 'an id' ? `/projects/${id}` : form === 'a slug' ? projectAddress(id) : `/projects/${folder}`);
      await waitForUiState(page, 'project.head', 'ready');
      const first = firstBeat(page);
      await shell.listening();
      await input(page);
      expect((await first).request().postDataJSON()).toEqual({ project_id: id });
    });
  }

  test('shows no project while the dashboard shows, and the project at once as Projects shows it', async ({ page, people, projects, shell, dashboard }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Behind'), members: [me.handle!] });
    await shell.open(`${projectAddress(project)}#dash`);
    await expect(dashboard.screen).toBeVisible();
    const first = firstBeat(page);
    await shell.listening();
    await input(page);
    const answered = await first;
    expect(answered.request().postDataJSON()).toEqual({ project_id: null });
    const id = await idOf(answered);

    const shown = nextBeatOf(page, id, project);
    await shell.projectsTab.click();
    expect((await shown).status()).toBe(204);

    const behind = nextBeatOf(page, id, null);
    await shell.dashboardTab.click();
    expect((await behind).status()).toBe(204);
  });

  test('shows no project while Chat shows, and the project at once as Projects shows it', async ({ page, people, projects, shell, timeline, chatScreen }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Behind'), members: [me.handle!] });
    await timeline.open(project);
    const first = firstBeat(page);
    await shell.listening();
    await input(page);
    const answered = await first;
    expect(answered.request().postDataJSON()).toEqual({ project_id: project });
    const id = await idOf(answered);

    const behind = nextBeatOf(page, id, null);
    await shell.chatTab.click();
    await expect(chatScreen.root).toBeVisible();
    expect((await behind).status()).toBe(204);

    const shown = nextBeatOf(page, id, project);
    await shell.projectsTab.click();
    expect((await shown).status()).toBe(204);
  });

  test('shows no project on a page of none', async ({ page, people, shell }) => {
    await people.signIn();
    await shell.open('/profile');
    const first = firstBeat(page);
    await shell.listening();
    await input(page);
    expect((await first).request().postDataJSON()).toEqual({ project_id: null });
  });

  test('sends its away as it hides, and beats afresh as it comes back', async ({ page, people, shell, device }) => {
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

  test('sends its away after two minutes without input, and beats afresh at the next', async ({ page, people, shell }) => {
    await people.signIn();
    await page.clock.install();
    await shell.open('/profile');
    const first = firstBeat(page);
    await shell.listening();
    await standStill(page);
    await input(page);
    const id = await idOf(await first);
    const requests = sent(page);

    // It beats to 119 seconds, each beat answered before the next, so that an away its idle sent
    // early goes out at once rather than behind a beat; and no away goes with them.
    for (const beats of [1, 2, 3]) {
      const beat = nextBeat(page, id);
      await page.clock.runFor(30_000);
      await expect.poll(() => [...requests]).toEqual(Array<string>(beats).fill(`PUT ${PAGES}/${id}`));
      expect((await beat).status()).toBe(204);
    }
    await page.clock.runFor(29_000);
    expect(requests).toEqual(Array<string>(3).fill(`PUT ${PAGES}/${id}`));

    // Its away at the last second.
    const gone = away(page, id);
    await page.clock.runFor(1_000);
    await gone;

    const again = firstBeat(page);
    await input(page);
    expect(await idOf(await again)).not.toBe(id);
  });

  test('beats afresh once the server has ended its page', async ({ page, people, shell, backendUrl }) => {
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

  test('beats nothing at the handle step', async ({ page, people, shell }) => {
    await people.firstSignIn();
    await page.clock.install();
    const requests = sent(page);
    await shell.open();

    await page.mouse.move(100, 100);
    await page.clock.fastForward(31_000);
    expect(requests).toEqual([]);
  });
});
