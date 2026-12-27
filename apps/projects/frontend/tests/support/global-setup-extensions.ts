/**
 * App-owned global setup — run by the template's global setup (tests/support/global-setup.ts) in
 * the runner's own process, before it seeds the run's database.
 * Modify this file to give the Playwright run app-specific setup.
 * This file is never overwritten by template updates.
 */

import type { FullConfig } from '@playwright/test';
import { requireCodeProxyPrograms } from './code-proxy';
import { holdTestSuiteLock } from './test-suite-lock';

/** The app's setup of a Playwright run, given the run's resolved config. */
export async function loadAppGlobalSetup(config: FullConfig): Promise<void> {
  // Before the wait for the lock: a run with nothing built ends at once.
  requireCodeProxyPrograms();
  // One run at a time across the project's environments, held until this runner ends; a run on
  // one worker takes none.
  await holdTestSuiteLock(config.workers);
}
