/**
 * Domain-specific test fixtures.
 * App-owned — extends infrastructure fixtures with domain page objects.
 *
 * `people` signs the spec in as a fresh person, `shell` is what the page has around every screen, `handleStep` the step
 * at a first sign-in, and `profile` the profile page. `apps` is the frames of the tests' apps, each of which answers well
 * again after the spec, and the harbour's weather is over by then. `outage` takes the pages' streams away, until the
 * spec's end at the latest, and `pageServer` has a newer version of the page until then. `device` is the page's service
 * worker and the notifications. `coreOpen`, the worker's, waits until its Core can sign somebody in, and has the
 * harbour's web socket: as that opens every page's stream ends.
 */

/* eslint-disable react-hooks/rules-of-hooks */
import { expect } from '@playwright/test';
import { infrastructureFixtures } from './fixtures-infrastructure';
import { Device } from './device';
import { Outage } from './outage';
import { FramesPage } from './page-objects/frames-page';
import { HandleStepPage } from './page-objects/handle-step-page';
import { ProfilePage } from './page-objects/profile-page';
import { ShellPage } from './page-objects/shell-page';
import { PageServer } from './page-server';
import { People } from './people';

interface DomainFixtures {
  people: People;
  shell: ShellPage;
  handleStep: HandleStepPage;
  profile: ProfilePage;
  apps: FramesPage;
  outage: Outage;
  pageServer: PageServer;
  device: Device;
}

interface DomainWorkerFixtures {
  coreOpen: void;
}

export const test = infrastructureFixtures.extend<DomainFixtures, DomainWorkerFixtures>({
  // Core reads the keys of the Keycloak that it serves over its own port, for which it has to be up itself, and
  // leads nobody to the form before.
  coreOpen: [
    async ({ _serviceManager: { backendUrl, app } }, use) => {
      await expect.poll(async () => (await fetch(`${backendUrl}/api/core/public/sign-in`)).status, { timeout: 30_000 }).toBe(200);
      await expect.poll(async () => (await fetch(`${app.tinySiteUrl}/testing/harbour/connected`)).status, { timeout: 30_000 }).toBe(204);
      await use();
    },
    { scope: 'worker', auto: true },
  ],
  people: async ({ page, auth, frontendUrl }, use) => {
    await use(new People(page, auth, frontendUrl));
  },
  shell: async ({ page }, use) => {
    await use(new ShellPage(page));
  },
  handleStep: async ({ page }, use) => {
    await use(new HandleStepPage(page));
  },
  profile: async ({ page }, use) => {
    await use(new ProfilePage(page));
  },
  apps: async ({ page, _serviceManager }, use) => {
    const apps = new FramesPage(page, _serviceManager.app.tinySiteUrl);
    await use(apps);
    await apps.clearUp();
  },
  outage: async ({ page, backendUrl }, use) => {
    const outage = new Outage(page, backendUrl);
    await use(outage);
    await outage.end();
  },
  pageServer: async ({ page, frontendUrl }, use) => {
    const pageServer = new PageServer(page, frontendUrl);
    await use(pageServer);
    await pageServer.clearUp();
  },
  device: async ({ page }, use) => {
    await use(new Device(page));
  },
});

export type { InfrastructureFixtures } from './fixtures-infrastructure';
export { expect } from '@playwright/test';
