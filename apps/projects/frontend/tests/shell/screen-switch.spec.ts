/**
 * A switch that never blanks the screen (H5): the router keeps the screen it leaves until the
 * project's head and its timeline are read, or a draft's chats, and until a document's tab has its
 * document; the project's tab reads its project's on hover or touch, so that its switch waits for
 * nothing. What the page shows is read at each change of its DOM, by the page's clock, so that a screen
 * drawn between two reads shows in the record. The loading bar of a wait that lasts is
 * loading-bar.browser.test.tsx's, and that a switch of the app shows it create-project.spec.ts's.
 */

import type { Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { makeUnique, waitForUiState } from '../support/helpers';
import { slowNetwork } from '../support/network';

const WORDS = Array.from({ length: 160 }, (_, index) => `word${index}`).join(' ');
/** A document long enough to be a card on the timeline, whose Open opens it. */
const card = (title: string) => `---\ntitle: ${title}\n---\n\n${WORDS}\n`;
const PHONE = { width: 390, height: 844 };

/** What the page shows at a change of its DOM. */
interface Shown {
  /** The head's name, none without a head. */
  name: string | null;
  /** The timeline's items. */
  items: number;
  /** A document's tab drawn without its title. */
  untitled: boolean;
  /** The new project's screen: a head with no members. */
  fresh: boolean;
  /** When, by the page's clock. */
  at: number;
}

interface Watched {
  shown: Shown[];
  /** Each read the page made, by its path, and when its answer had come. */
  reads: { path: string; end: number }[];
}

/** What the page shows from the call on, each change of it, and what it reads; read by the answer. */
async function watch(page: Page): Promise<() => Promise<Watched>> {
  await page.evaluate(() => {
    const record: Watched = { shown: [], reads: [] };
    const one = (testId: string) => document.querySelector(`[data-testid="${testId}"]`);
    const look = () => {
      const shown = {
        name: one('project.name')?.textContent ?? null,
        items: document.querySelectorAll('[data-testid="timeline.item"]').length,
        untitled: Array.from(document.querySelectorAll('[data-testid="overlay"]')).some((tab) => !tab.querySelector('[data-testid="overlay.title"]')?.textContent),
        fresh: one('project.head') !== null && one('project.members') === null,
      };
      const last = record.shown.at(-1);
      if (last === undefined || (Object.keys(shown) as (keyof typeof shown)[]).some((key) => last[key] !== shown[key])) {
        record.shown.push({ ...shown, at: performance.now() });
      }
    };
    look();
    new MutationObserver(look).observe(document.body, { subtree: true, childList: true, characterData: true });
    new PerformanceObserver((entries) => {
      for (const entry of entries.getEntries() as PerformanceResourceTiming[]) record.reads.push({ path: new URL(entry.name).pathname, end: entry.responseEnd });
    }).observe({ type: 'resource' });
    (window as unknown as { record: Watched }).record = record;
  });
  return () => page.evaluate(() => (window as unknown as { record: Watched }).record);
}

/** The head's name and the timeline's items, each change of them in order. */
const screens = (shown: Shown[]) =>
  shown
    .map(({ name, items }) => [name, items])
    .filter((each, index, all) => index === 0 || each[0] !== all[index - 1][0] || each[1] !== all[index - 1][1]);

/** The project's head and its timeline, once both are read. */
const projectRead = (page: Page, id: string) =>
  Promise.all(
    [`/api/projects/ui/projects/${id}`, `/api/projects/ui/projects/${id}/timeline`].map((path) =>
      page.waitForResponse((response) => response.request().method() === 'GET' && new URL(response.url()).pathname === path),
    ),
  );

test.describe('A switch of screens', () => {
  test('to a project not read yet keeps the screen it leaves, its head and timeline, until the project’s head and timeline are read', { tag: ['@core', '@flow'] }, async ({
    page,
    people,
    projects,
    projectList,
    timeline,
    projectHead,
  }) => {
    const me = await people.signIn();
    const a = makeUnique('A');
    const aId = await projects.makeWithSession({ name: a, members: [me.handle!] });
    await projects.place(aId, { kind: 'document', title: 'At A', text: card('At A') });
    const b = makeUnique('B');
    const bId = await projects.makeWithSession({ name: b, members: [me.handle!] });
    const atB = await projects.place(bId, { kind: 'document', title: 'At B', text: card('At B') });
    await timeline.open(aId);
    await expect(timeline.items).toHaveCount(1);

    const record = await watch(page);
    await projectList.tab(b).click();
    await expect(projectHead.name).toHaveText(b);
    await expect(timeline.item(atB).root).toBeVisible();

    expect(screens((await record()).shown)).toEqual([
      [a, 1],
      [b, 1],
    ]);
  });

  test('to a project whose tab was under the mouse waits for nothing: the tab read its head and timeline', { tag: '@cache' }, async ({
    page,
    people,
    projects,
    projectList,
    timeline,
    projectHead,
  }) => {
    const me = await people.signIn();
    const aId = await projects.makeWithSession({ name: makeUnique('A'), members: [me.handle!] });
    const b = makeUnique('B');
    const bId = await projects.makeWithSession({ name: b, members: [me.handle!] });
    const atB = await projects.place(bId, { kind: 'document', title: 'At B', text: card('At B') });
    await timeline.open(aId);

    const read = projectRead(page, bId);
    await projectList.tab(b).hover();
    await read;

    // No read the page sends is answered until the project shows, so that one the switch waited for would keep it
    // away. The tab is pressed by the keyboard: past eight seconds a read held brings the connection's tint over the
    // page, which takes every click.
    const restore = await slowNetwork(page, 600_000);
    await projectList.tab(b).press('Enter');
    await expect(projectHead.name).toHaveText(b);
    await expect(timeline.item(atB).root).toBeVisible();
    await restore();
  });

  test('to a document keeps the screen it leaves until the document is read: no tab stands without its document', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    docTabs,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Tabs'), members: [me.handle!] });
    const trip = await projects.place(id, { kind: 'document', title: 'The trip', text: card('The trip') });
    const route = await projects.place(id, { kind: 'document', title: 'The route', text: card('The route') });
    await timeline.open(id);

    const record = await watch(page);
    await timeline.item(trip).card.open.click();
    await expect(overlay.title).toHaveText('The trip');
    await docTabs.first.click();
    await expect(overlay.root).toHaveCount(0);
    await timeline.item(route).card.open.click();
    await expect(overlay.title).toHaveText('The route');

    const { shown } = await record();
    expect(shown.filter((each) => each.untitled)).toEqual([]);
  });

  test('from a new project to its draft, at its first send, keeps the new project’s screen until the draft’s chats are read', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    projectList,
    projectHead,
    controller,
    definitionChat,
    chats,
  }) => {
    await people.signIn();
    await page.goto('/');
    await waitForUiState(page, 'projects.list', 'ready');
    await projectList.newProject.click();
    await expect(definitionChat.empty).toBeVisible();

    const opened = await chats.openingNew();
    await definitionChat.field.fill('Let us plan the summer trip.');
    const record = await watch(page);
    const created = projectList.created();
    await definitionChat.send.click();
    const id = (await created).fields!.project as string;
    const head = await projects.head(id);
    await expect(page).toHaveURL(`/projects/${head.address}`);
    await expect(definitionChat.messageTexts).toHaveText(['Let us plan the summer trip.']);
    const session = await opened(head.address);
    // The address and the message are the new project's screen's as well, until the switch: the members are the draft's alone.
    await expect(projectHead.members).toBeVisible();

    const { shown, reads } = await record();
    const left = shown.find((each) => !each.fresh)!.at;
    const read = reads.find((each) => each.path === `/api/projects/ui/projects/${id}/chats`)!.end;
    expect(left).toBeGreaterThanOrEqual(read);
    await controller.finish(chats.store, session, 'success', 'Noted.');
  });
});

test.describe('A switch of screens on a phone', () => {
  test.use({ viewport: PHONE, hasTouch: true });

  test('from the home to a project whose row is touched reads its head and timeline from the touch', { tag: '@cache' }, async ({ page, people, projects, projectList, shell }) => {
    const me = await people.signIn();
    const name = makeUnique('B');
    const id = await projects.makeWithSession({ name, members: [me.handle!] });
    await shell.open('/');
    await expect(shell.home).toBeVisible();

    const read = projectRead(page, id);
    await projectList.tab(name).dispatchEvent('touchstart');
    await read;
  });
});
