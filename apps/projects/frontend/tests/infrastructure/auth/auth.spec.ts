/**
 * Authentication Flow Tests
 *
 * Tests for OIDC authentication integration:
 * - Login redirect where nobody is signed in, the path and its query kept for the way back
 * - The gate's words on a 500, and its Retry, which signs in by the real session and its name
 * - Logout flow
 * A sign-in that runs out under an open page is tests/shell/sign-in.spec.ts's.
 * How the person's name, avatar and menu look is src/components/shell/avatar-menu.browser.test.tsx's.
 */

import { test, expect } from '../../support/fixtures'
import { AuthPage } from './AuthPage'

test.describe('Authentication', () => {
  test.describe('Login Redirect on 401', () => {
    test('preserves full path including query params in redirect', { tag: '@auth' }, async ({ page }) => {
      const loginRequestPromise = page.waitForRequest(request =>
        request.url().includes('/api/core/ui/auth/login')
      )

      // Use a path no app redirects: '/' often redirects to a landing page
      // (e.g. /devices), which drops the query string before the 401.
      await page.goto('/items?filter=active&sort=name')

      const loginRequest = await loginRequestPromise

      const url = new URL(loginRequest.url())
      const redirectParam = url.searchParams.get('redirect')
      expect(redirectParam).toContain('/items')
      expect(redirectParam).toContain('filter=active')
      expect(redirectParam).toContain('sort=name')
    })
  })

  test.describe('Auth Error and Retry', () => {
    test('shows error screen when auth returns 500', { tag: '@auth' }, async ({ page, auth }) => {
      await auth.forceError(500)

      await page.goto('/')

      const authPage = new AuthPage(page)

      await authPage.waitForErrorScreen()
      await expect(authPage.errorScreen).toBeVisible()
      await expect(authPage.errorScreen).toContainText('The server encountered an error.')
      await expect(authPage.retryButton).toBeVisible()
    })

    test('retry button triggers new auth check', { tag: '@wire' }, async ({ page, auth }) => {
      await auth.forceError(500)
      await auth.createSession({ name: 'Retry User', roles: ['editor'] })

      await page.goto('/')

      const authPage = new AuthPage(page)

      await authPage.waitForErrorScreen()
      await expect(authPage.errorScreen).toBeVisible()

      await authPage.clickRetry()

      await authPage.waitForAuthenticated()
      await expect(authPage.userName).toHaveText('Retry User')
    })
  })

  test.describe('Logout Flow', () => {
    test('clicking logout navigates to logout endpoint', { tag: '@auth' }, async ({ page, auth }) => {
      await auth.createSession({ name: 'Logout User', roles: ['editor'] })

      await page.goto('/')

      const authPage = new AuthPage(page)
      await authPage.waitForAuthenticated()

      await authPage.openUserDropdown()
      await authPage.waitForDropdownOpen()

      const logoutRequestPromise = page.waitForRequest(request =>
        request.url().includes('/api/core/ui/auth/logout')
      )

      await authPage.clickLogout()

      const logoutRequest = await logoutRequestPromise
      expect(logoutRequest.url()).toContain('/api/core/ui/auth/logout')
    })
  })
})
