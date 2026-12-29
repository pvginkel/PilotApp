/**
 * An exception toast's copy button
 *
 * An exception toast swaps its icon for a button that copies the error's
 * diagnostics, where GET /api/projects/ui/ui-setup reports expose_internals. Playwright's
 * backends run under FLASK_ENV=testing, a local stage, which exposes them.
 * What a press copies is src/components/primitives/toast-copy.browser.test.tsx's.
 */

import { test, expect } from '../../support/fixtures'

test.describe('Toast diagnostics', () => {
  test('an exception toast has its copy button where the backend exposes internals', { tag: '@wire' }, async ({ page, auth, backendUrl, testEvents }) => {
    await auth.createSession({ roles: ['editor'] })
    const response = await page.request.get(`${backendUrl}/api/projects/ui/ui-setup`)
    expect(response.ok()).toBe(true)
    const { expose_internals: exposeInternals } = (await response.json()) as { expose_internals: boolean }
    expect(exposeInternals).toBe(true)

    await page.goto('/')

    await page.evaluate(() => {
      window.dispatchEvent(
        new CustomEvent('app:testing:show-exception', {
          detail: { message: 'toast diagnostics integration', error: new Error('toast diagnostics wiring') },
        })
      )
    })

    const toast = page.getByTestId('app-shell.toast.item').filter({ hasText: 'toast diagnostics integration' })
    await expect(toast.getByTestId('app-shell.toast.copy-button')).toBeVisible()
    // In test mode Playwright hears of the toast, too.
    await testEvents.waitForEvent(event => event.kind === 'toast' && event.message === 'toast diagnostics integration')
  })
})
