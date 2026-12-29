/**
 * The Core that each worker runs beside its backend (tests/support/core.ts), as the page's origin reaches
 * it: someone who signs in there is who its auth/self names, by the cookies of the browser. The requests
 * are the browser's own, sent beside the page; what the page makes of its sign-in is
 * tests/shell/sign-in.spec.ts's. That a Core refused its port starts on another is server-start.spec.ts's.
 */

import { randomUUID } from 'node:crypto';
import { expect, test } from '../support/fixtures';

const SELF = '/api/core/ui/auth/self';

test.describe('The worker’s Core, at the page’s origin', () => {
  test('reads back whom it signed in with one call', { tag: '@harness' }, async ({ page }) => {
    expect((await page.request.get(SELF)).status()).toBe(401);

    const ada = { subject: `core-${randomUUID()}`, name: 'Ada Example', email: 'ada@example.com', roles: ['editor'] };
    const signedIn = await page.request.post('/api/core/testing/auth/session', { data: ada });
    expect(signedIn.status(), await signedIn.text()).toBe(201);

    const self = await page.request.get(SELF);
    expect(self.status(), await self.text()).toBe(200);
    expect(await self.json()).toMatchObject(ada);
  });

  test('sends the browser to its Keycloak’s form, and has it back at the origin it came from', { tag: '@harness' }, async ({ page, frontendUrl }) => {
    const form = await page.request.get(`/api/core/ui/auth/login?redirect=${SELF}`);
    expect(form.status(), await form.text()).toBe(200);
    // Keycloak is no part of Pilot, and has an address of its own.
    expect(new URL(form.url()).origin).not.toBe(frontendUrl);

    const subject = `core-${randomUUID()}`;
    const back = await page.request.post(form.url(), { form: { subject, name: 'Grace Example', roles: 'editor' } });
    expect(back.status(), await back.text()).toBe(200);
    expect(back.url()).toBe(`${frontendUrl}${SELF}`);
    expect(await back.json()).toMatchObject({ subject, name: 'Grace Example', roles: ['editor'] });
  });
});
