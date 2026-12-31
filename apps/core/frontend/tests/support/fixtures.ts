/**
 * Domain-specific test fixtures.
 * App-owned — extends infrastructure fixtures with domain page objects.
 *
 * `people` signs the spec in as a fresh person, `shell` is what the page has around every screen, and
 * `handleStep` the step at a first sign-in. `signInOpen`, the worker's, waits until its Core can sign somebody in.
 */

/* eslint-disable react-hooks/rules-of-hooks */
import { expect } from '@playwright/test';
import { infrastructureFixtures } from './fixtures-infrastructure';
import { HandleStepPage } from './page-objects/handle-step-page';
import { ShellPage } from './page-objects/shell-page';
import { People } from './people';

interface DomainFixtures {
  people: People;
  shell: ShellPage;
  handleStep: HandleStepPage;
}

interface DomainWorkerFixtures {
  signInOpen: void;
}

export const test = infrastructureFixtures.extend<DomainFixtures, DomainWorkerFixtures>({
  // Core reads the keys of the Keycloak that it serves over its own port, for which it has to be up itself, and
  // leads nobody to the form before.
  signInOpen: [
    async ({ _serviceManager }, use) => {
      const signIn = `${_serviceManager.backendUrl}/api/core/public/sign-in`;
      await expect.poll(async () => (await fetch(signIn)).status, { timeout: 30_000 }).toBe(200);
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
});

export type { InfrastructureFixtures } from './fixtures-infrastructure';
export { expect } from '@playwright/test';
