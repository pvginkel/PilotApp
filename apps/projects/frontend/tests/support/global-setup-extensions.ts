/**
 * App-owned global setup — run by the template's global setup (tests/support/global-setup.ts) in
 * the runner's own process, before it seeds the run's databases, and the app's seeds among those.
 * Modify this file to give the Playwright run app-specific setup.
 * This file is never overwritten by template updates.
 */

import type { FullConfig } from '@playwright/test';
import { requireCodeProxyPrograms } from './code-proxy';
import { CORE_SEED } from './core';
import type { Seed } from './helpers/pg-admin';
import { holdTestSuiteLock } from './test-suite-lock';

/** The app's setup of a Playwright run, given the run's resolved config. */
export async function loadAppGlobalSetup(config: FullConfig): Promise<void> {
  // Before the wait for the lock: a run with nothing built ends at once.
  requireCodeProxyPrograms();
  // One run at a time across the project's environments, held until this runner ends; a run on
  // one worker takes none.
  await holdTestSuiteLock(config.workers);
}

/** The seeds of the backends that the app's services run beside each worker's own. */
export function loadAppSeeds(): Seed[] {
  return [CORE_SEED];
}
