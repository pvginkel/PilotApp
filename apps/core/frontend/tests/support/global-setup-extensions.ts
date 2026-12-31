/**
 * App-owned global setup — run by the template's global setup (tests/support/global-setup.ts) in
 * the runner's own process, before it seeds the run's database.
 * Modify this file to give the Playwright run app-specific setup.
 * This file is never overwritten by template updates.
 */

import type { FullConfig } from '@playwright/test';
import { buildTinyPage } from './tiny-app';

type LoadAppGlobalSetup = (config: FullConfig) => Promise<void>;

/** The app's setup of a Playwright run, given the run's resolved config. */
export const loadAppGlobalSetup: LoadAppGlobalSetup = async () => buildTinyPage();
