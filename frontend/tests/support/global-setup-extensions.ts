/**
 * App-owned global setup — run by the template's global setup (tests/support/global-setup.ts) in
 * the runner's own process, before it seeds the run's database.
 * Modify this file to give the Playwright run app-specific setup.
 * This file is never overwritten by template updates.
 */

import type { FullConfig } from '@playwright/test';
import { holdTestSuiteLock } from './test-suite-lock';

/** The app's setup of a Playwright run, given the run's resolved config. */
// eslint-disable-next-line @typescript-eslint/no-unused-vars -- used once the lock reads the workers
export async function loadAppGlobalSetup(_config: FullConfig): Promise<void> {
  // One run at a time across the project's environments, held until this runner ends.
  await holdTestSuiteLock();
}
