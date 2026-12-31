/** The form of the Keycloak that the worker's Core serves, to which a browser is led to sign in: whoever fills it in is who they say. */

import { randomUUID } from 'node:crypto';
import type { Page } from '@playwright/test';

/** Signs somebody in, a fresh person unless `subject` is given, who has the role. */
export async function fillIn(page: Page, { subject = randomUUID(), name = 'Test Person' }: { subject?: string; name?: string } = {}): Promise<void> {
  await page.getByLabel('Subject').fill(subject);
  await page.getByLabel('Name').fill(name);
  await page.getByRole('button', { name: 'Sign in' }).click();
}
