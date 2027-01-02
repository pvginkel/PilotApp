/**
 * Domain-specific test fixtures.
 * App-owned — extends infrastructure fixtures with domain page objects.
 *
 * `page` is the app's page in the frame of the shell's, and so is every page that the spec opens
 * (framed-page.ts, whose `topPage()` is the shell's).
 *
 * `people` signs the spec in as a fresh person, `projects` puts projects on the record, `links` sets
 * what links in text, `linkReads` holds the reads of links, `controller` drives the worker's fake controller, `editors` puts
 * environments with a VS Code in its fleet and reads what arrives there, `outage` takes the stream of Pilot's page down, `hearing` says when the app's page hears its server, `pageServer` gives the app's page server a newer version of the page, `shell` is the frame every
 * screen of the app's sits in, `around` what Pilot's shell, Core's page, has around the app, `usage` the usage ring there and
 * the ring's popover, `profile` the person's own page, which is the shell's too, `projectList` the side column's
 * list, `projectHead` a project's head, `timeline` its timeline, `overlay` a document opened, in its
 * tab or its view, or the session log over the timeline,
 * `sessionLog` a work item's session log in it, `debrief` a done work item's debrief there, `docTabs` the desktop's tab line under the head, `panel`
 * the side panel beside it, `chat` its Chat tab,
 * `phoneTabs` a phone's tabs at the bottom and the page over them,
 * `chats` puts a project's chats in the store's fake environment and sends their messages,
 * `conversations` a calling session's conversations with Pilot there, and `conversation` one's
 * transcript in the overlay,
 * `browserPush` gives the spec's browser its notifications permission and a push subscription from
 * the worker's fake push service, `device` the page as its device: the pushes its service worker
 * shows, the notifications standing there and the page's visibility,
 * `storeUpdate` makes the store's update and asks its lift, lifting one a spec left standing, and
 * `waits` adds the brain's waits, fires them, places their runs and closes them. `dashboard` is the
 * dashboard, the screen beside Projects, `dashboardBounds` sets its engine's bounds, and
 * `savedViews` saves and removes its views through the API and `customRatios` makes its ratios.
 * `chatScreen` is the Chat screen: its head, its list, the open chat's column and the pickers and
 * the Environments popup it opens.
 * `conditions`, the worker's, reads what the gold bar reads, `coresPeople` has the worker's backend take
 * the people of its Core before its first test, `store` puts the store on that backend, and `warmFrontend` has the worker's dev server serve the app once
 * before the worker's first test. `poolGuard` fails a test where a thread of
 * the worker's backend checked out a second connection of its pool while it held one,
 * `statementCap` one where the worker's backend sent a statement over its bound, and `lineGuard` one
 * where a statement or a transaction of it has tables of both sides of the line between Agents' side
 * and the rest. `routeGuard` fails one whose page asked the API for a path that no route has, or that
 * is not that page's to ask for.
 */

/* eslint-disable react-hooks/rules-of-hooks */
import { expect } from '@playwright/test';

import { BrowserPush } from './browser-push';
import { Chats, recordStore } from './chats';
import { Collection } from './collection';
import { RUN_PREFIX_VARIABLE } from './helpers/pg-admin';
import { Conversations } from './conversations';
import { CustomRatios } from './custom-ratios';
import { Outage } from './connection';
import { Hearing } from './hearing';
import { Conditions, Controller } from './controller';
import { DashboardBounds } from './dashboard-bounds';
import { Device } from './device';
import { Editors } from './editors';
import { infrastructureFixtures } from './fixtures-infrastructure';
import { makeUnique } from './helpers';
import { framedBrowser } from './framed-page';
import { createSession } from './helpers/auth-factory';
import { LinkReads } from './link-reads';
import { Links } from './links';
import { AroundPage } from './page-objects/around-page';
import { PageServer } from './page-server';
import { ChatPage } from './page-objects/chat-page';
import { ConversationPage } from './page-objects/conversation-page';
import { DashboardPage } from './page-objects/dashboard-page';
import { DocTabsPage } from './page-objects/doc-tabs-page';
import { DebriefPage } from './page-objects/debrief-page';
import { OverlayPage } from './page-objects/overlay-page';
import { PanelPage } from './page-objects/panel-page';
import { PhoneTabsPage } from './page-objects/phone-tabs-page';
import { ProfilePage } from './page-objects/profile-page';
import { ChatScreenPage } from './page-objects/chat-screen-page';
import { ProjectHeadPage } from './page-objects/project-head-page';
import { ProjectListPage } from './page-objects/project-list-page';
import { SessionLogPage } from './page-objects/session-log-page';
import { ShellPage } from './page-objects/shell-page';
import { TimelinePage } from './page-objects/timeline-page';
import { UsagePage } from './page-objects/usage-page';
import { chooseHandle, People, tookCoresPeople } from './people';
import { Projects } from './projects';
import { RouteGuard } from './route-guard';
import { SavedViews } from './saved-views';
import { StandaloneChats } from './standalone-chats';
import { StoreUpdate } from './store-update';
import { Waits } from './waits';

interface DomainFixtures {
  people: People;
  projects: Projects;
  collection: Collection;
  links: Links;
  linkReads: LinkReads;
  controller: Controller;
  editors: Editors;
  outage: Outage;
  hearing: Hearing;
  pageServer: PageServer;
  shell: ShellPage;
  around: AroundPage;
  usage: UsagePage;
  profile: ProfilePage;
  chatScreen: ChatScreenPage;
  projectList: ProjectListPage;
  projectHead: ProjectHeadPage;
  timeline: TimelinePage;
  overlay: OverlayPage;
  sessionLog: SessionLogPage;
  debrief: DebriefPage;
  docTabs: DocTabsPage;
  panel: PanelPage;
  phoneTabs: PhoneTabsPage;
  chat: ChatPage;
  definitionChat: ChatPage;
  chats: Chats;
  standaloneChats: StandaloneChats;
  conversations: Conversations;
  conversation: ConversationPage;
  browserPush: BrowserPush;
  device: Device;
  storeUpdate: StoreUpdate;
  waits: Waits;
  dashboard: DashboardPage;
  dashboardBounds: DashboardBounds;
  savedViews: SavedViews;
  customRatios: CustomRatios;
  poolGuard: void;
  statementCap: void;
  lineGuard: void;
  routeGuard: RouteGuard;
}

interface DomainWorkerFixtures {
  conditions: Conditions;
  coresPeople: void;
  store: void;
  warmFrontend: void;
}

export const test = infrastructureFixtures.extend<DomainFixtures, DomainWorkerFixtures>({
  browser: [async ({ browser }, use) => use(framedBrowser(browser)), { scope: 'worker' }],
  people: async ({ page, auth, backendUrl, frontendUrl }, use) => {
    await use(new People(page, auth, backendUrl, frontendUrl));
  },
  projects: async ({ page, backendUrl }, use) => {
    const projects = new Projects(page, backendUrl);
    await use(projects);
    await projects.settle();
  },
  collection: async ({ page, backendUrl }, use, testInfo) => {
    const database = `${process.env[RUN_PREFIX_VARIABLE]}_w${testInfo.parallelIndex}`;
    const collection = new Collection(page, backendUrl, database);
    await use(collection);
    await collection.restore();
  },
  links: async ({ page, backendUrl }, use) => {
    const links = new Links(page, backendUrl);
    await use(links);
    await links.set({});
  },
  linkReads: async ({ page, backendUrl }, use) => {
    const linkReads = new LinkReads(page, backendUrl);
    await use(linkReads);
    await linkReads.hold(false);
  },
  controller: async ({ page, backendUrl, conditions }, use) => {
    const controller = new Controller(page, backendUrl, conditions);
    await use(controller);
    await controller.restore();
  },
  editors: async ({ page, controller, _serviceManager }, use) => {
    await use(new Editors(page, controller, _serviceManager.app.fakeEditorUrl));
  },
  outage: async ({ page, frontendUrl }, use) => {
    const outage = new Outage(page, frontendUrl);
    await use(outage);
    await outage.end();
  },
  hearing: async ({ page }, use) => {
    await use(new Hearing(page));
  },
  pageServer: async ({ page, frontendUrl }, use) => {
    const pageServer = new PageServer(page, frontendUrl);
    await use(pageServer);
    await pageServer.clearUp();
  },
  conditions: [
    async ({ playwright, _serviceManager }, use) => {
      const conditions = await Conditions.open(playwright, _serviceManager.backendUrl, _serviceManager.frontendUrl);
      // The backend opens its fleet stream before it listens, so the outage holds from that first
      // failed open until the stream reconnects.
      await conditions.outage(false);
      await use(conditions);
      await conditions.dispose();
    },
    { scope: 'worker', auto: true },
  ],
  // The worker's backend follows its Core, and is ready once it has begun to (people.ts).
  coresPeople: [
    async ({ playwright, _serviceManager }, use) => {
      await tookCoresPeople(playwright, _serviceManager.backendUrl, _serviceManager.frontendUrl);
      await use();
    },
    { scope: 'worker', auto: true },
  ],
  // The store the worker's backend runs every chat's session in, the one its record names, as on a
  // switched stage (chats.ts).
  store: [
    async ({ playwright, _serviceManager }, use) => {
      await recordStore(playwright, _serviceManager.backendUrl, _serviceManager.frontendUrl);
      await use();
    },
    { scope: 'worker', auto: true },
  ],
  // The worker's dev server starts on an empty dependency cache (process/servers.ts), so the first
  // page it serves waits for the dependencies' pre-bundling and every module's transform: on a
  // loaded node, the whole of a 10 s wait armed before that page, and longer than the shell gives the
  // app. Loaded here once, by somebody signed in and on the fixture's own timeout, the app is served
  // from the server's cache to every test's page.
  warmFrontend: [
    async ({ browser, _serviceManager }, use) => {
      const page = await browser.newPage();
      const { frontendUrl, backendUrl } = _serviceManager;
      await createSession(page.request, frontendUrl, { subject: makeUnique('harness'), roles: ['editor'] });
      // The shell makes no frame before its person has a handle.
      await chooseHandle(page.request, backendUrl, frontendUrl, makeUnique('h', 8));
      await page.goto(frontendUrl);
      await expect(page.getByTestId('app-shell.root')).toBeVisible({ timeout: 110_000 });
      await page.close();
      await use();
    },
    { scope: 'worker', auto: true, timeout: 120_000 },
  ],
  shell: async ({ page }, use) => {
    await use(new ShellPage(page));
  },
  around: async ({ page }, use) => {
    await use(new AroundPage(page));
  },
  usage: async ({ page }, use) => {
    await use(new UsagePage(page));
  },
  profile: async ({ page }, use) => {
    await use(new ProfilePage(page));
  },
  chatScreen: async ({ page }, use) => {
    await use(new ChatScreenPage(page));
  },
  projectList: async ({ page }, use) => {
    await use(new ProjectListPage(page));
  },
  projectHead: async ({ page }, use) => {
    await use(new ProjectHeadPage(page));
  },
  timeline: async ({ page }, use) => {
    await use(new TimelinePage(page));
  },
  overlay: async ({ page }, use) => {
    await use(new OverlayPage(page));
  },
  sessionLog: async ({ page }, use) => {
    await use(new SessionLogPage(page));
  },
  debrief: async ({ page }, use) => {
    await use(new DebriefPage(page));
  },
  docTabs: async ({ page }, use) => {
    await use(new DocTabsPage(page));
  },
  panel: async ({ page }, use) => {
    await use(new PanelPage(page));
  },
  phoneTabs: async ({ page }, use) => {
    await use(new PhoneTabsPage(page));
  },
  chat: async ({ page }, use) => {
    await use(new ChatPage(page));
  },
  definitionChat: async ({ page }, use) => {
    await use(new ChatPage(page, 'feed'));
  },
  chats: async ({ page, backendUrl, frontendUrl, controller, playwright }, use) => {
    const chats = new Chats(page, backendUrl, frontendUrl, controller, playwright);
    await use(chats);
    await chats.dispose();
  },
  standaloneChats: async ({ page, backendUrl, controller, chats }, use) => {
    await use(new StandaloneChats(page, backendUrl, controller, chats));
  },
  conversation: async ({ page }, use) => {
    await use(new ConversationPage(page));
  },
  conversations: async ({ page, backendUrl, frontendUrl, chats, people, playwright }, use) => {
    const conversations = new Conversations(page, backendUrl, frontendUrl, chats, people, playwright);
    await use(conversations);
    await conversations.dispose();
  },
  browserPush: async ({ page, backendUrl }, use) => {
    await use(new BrowserPush(page, backendUrl));
  },
  device: async ({ page }, use) => {
    await use(new Device(page));
  },
  storeUpdate: async ({ page, backendUrl, conditions, chats }, use) => {
    const storeUpdate = new StoreUpdate(page, backendUrl, conditions, chats);
    await use(storeUpdate);
    await storeUpdate.restore();
  },
  waits: async ({ page, backendUrl }, use) => {
    await use(new Waits(page, backendUrl));
  },
  dashboard: async ({ page }, use) => {
    await use(new DashboardPage(page));
  },
  dashboardBounds: async ({ page, backendUrl }, use) => {
    const dashboardBounds = new DashboardBounds(page, backendUrl);
    await use(dashboardBounds);
    await dashboardBounds.set({});
  },
  savedViews: async ({ page, backendUrl }, use) => {
    await use(new SavedViews(page, backendUrl));
  },
  customRatios: async ({ page, backendUrl }, use) => {
    await use(new CustomRatios(page, backendUrl));
  },
  // The nestings the backend's pool guard kept (backend/app/utils/pool_guard.py), taken once the
  // test and the fixtures it used are done: the test's, its fixtures', or those of a thread a test
  // before it left running, whose stacks say so.
  poolGuard: [
    async ({ playwright, backendUrl }, use) => {
      await use();
      const request = await playwright.request.newContext({ baseURL: backendUrl });
      try {
        const response = await request.post('/api/projects/testing/pool-guard/take');
        expect(response.ok(), await response.text()).toBe(true);
        const { nestings } = (await response.json()) as { nestings: string[] };
        expect(nestings, nestings.join('\n\n')).toEqual([]);
      } finally {
        await request.dispose();
      }
    },
    { auto: true },
  ],
  // The statements over their bound the backend's statement cap kept
  // (backend/app/utils/statement_cap.py), taken once the test and the fixtures it used are done: the
  // test's, its fixtures', or those of a thread a test before it left running, whose stacks say so.
  statementCap: [
    async ({ playwright, backendUrl }, use) => {
      await use();
      const request = await playwright.request.newContext({ baseURL: backendUrl });
      try {
        const response = await request.post('/api/projects/testing/statement-cap/take');
        expect(response.ok(), await response.text()).toBe(true);
        const { statements } = (await response.json()) as { statements: string[] };
        expect(statements, statements.join('\n\n')).toEqual([]);
      } finally {
        await request.dispose();
      }
    },
    { auto: true },
  ],
  // What the backend's line guard found (backend/app/utils/line_guard.py), taken once the test and the
  // fixtures it used are done: the test's, its fixtures', or that of a thread a test before it left
  // running, whose stacks say so.
  lineGuard: [
    async ({ playwright, backendUrl }, use) => {
      await use();
      const request = await playwright.request.newContext({ baseURL: backendUrl });
      try {
        const response = await request.post('/api/projects/testing/line-guard/take');
        expect(response.ok(), await response.text()).toBe(true);
        const { crossings } = (await response.json()) as { crossings: string[] };
        expect(crossings, crossings.join('\n\n')).toEqual([]);
      } finally {
        await request.dispose();
      }
    },
    { auto: true },
  ],
  // The requests of every page of the test's to the API, one in another browser context with them, held
  // to its routes (route-guard.ts).
  routeGuard: [
    async ({ browser, frontendUrl }, use) => {
      const routeGuard = new RouteGuard(frontendUrl);
      browser.on('context', routeGuard.watch);
      await use(routeGuard);
      browser.off('context', routeGuard.watch);
      routeGuard.expectRouted();
    },
    { auto: true },
  ],
});

export type { InfrastructureFixtures } from './fixtures-infrastructure';
export { expect } from '@playwright/test';
