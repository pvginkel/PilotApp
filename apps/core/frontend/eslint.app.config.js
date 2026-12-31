// This app's own ESLint blocks, flat config objects: eslint.config.js
// (template-owned) spreads this array after its own blocks, so a block here
// can add an app's rules or override the template's. This file is app-owned:
// copier writes it once and never updates it.

import { noOwnObservers } from 'pilot-ui/lint'
import { noStandIns } from 'pilot-ui/testing/lint'
import reasonTag from './eslint.app.reason-tag.js'

const NO_BACKEND =
  'A unit test has no backend and fakes none: give the presentational part its props and callbacks, or prove it in a Playwright spec.'

export default [
  {
    // Playwright's tests, and those a helper of theirs declares: a `*.test.ts` there is the unit suite's.
    files: ['tests/**/*.ts'],
    ignores: ['tests/**/*.test.ts'],
    plugins: { app: { rules: { 'reason-tag': reasonTag } } },
    rules: { 'app/reason-tag': 'error' },
  },
  {
    // What measures a box does so by pilot-ui's piece. The template's segmented-tabs, which nothing draws,
    // has an observer of its own.
    files: ['src/**/*.{ts,tsx}'],
    ignores: ['src/components/primitives/segmented-tabs.tsx'],
    rules: { 'no-restricted-globals': ['error', noOwnObservers] },
  },
  {
    // The unit tests (vitest.config.ts) and what they share. pilot-ui's testing/faults.ts holds the same
    // line as a test runs.
    files: ['src/**/*.{test,spec}.{ts,tsx}', 'src/testing/**/*.{ts,tsx}', 'tests/**/*.test.{ts,tsx}'],
    rules: {
      'react-refresh/only-export-components': 'off',
      // The query client, the API's client and hooks, the page's stream and the providers that fetch. The API's types stay
      // open: a test's data is typed by them.
      '@typescript-eslint/no-restricted-imports': [
        'error',
        {
          paths: [
            { name: '@tanstack/react-query', message: NO_BACKEND },
            { name: 'msw', message: NO_BACKEND },
          ],
          patterns: [
            { group: ['**/lib/api/**'], allowTypeImports: true, message: NO_BACKEND },
            {
              group: [
                '**/providers',
                '**/providers/**',
                '**/components/auth/auth-gate',
                '**/contexts/toast-context-provider',
                '**/lib/query-client',
                '**/lib/event-stream',
                '**/lib/stream/core-stream',
                '**/workers/**',
                'msw/*',
              ],
              message: NO_BACKEND,
            },
          ],
        },
      ],
      'no-restricted-syntax': ['error', ...noStandIns],
    },
  },
]
