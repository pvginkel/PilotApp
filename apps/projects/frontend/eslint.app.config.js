// This app's own ESLint blocks, flat config objects: eslint.config.js
// (template-owned) spreads this array after its own blocks, so a block here
// can add an app's rules or override the template's. This file is app-owned:
// copier writes it once and never updates it.

import { join } from 'node:path'
import { noOwnObservers } from 'pilot-ui/lint'
import { noStandIns } from 'pilot-ui/testing/lint'
import { crossings, crossingsList } from './eslint.app.crossings.js'
import * as list from './eslint.app.crossings-list.js'
import reasonTag from './eslint.app.reason-tag.js'

const SRC = join(import.meta.dirname, 'src')

// The app's own rules, in one object: ESLint refuses two under one name for the same file.
const app = {
  rules: { 'reason-tag': reasonTag, crossings: crossings(list, SRC), 'crossings-list': crossingsList(SRC) },
}

const NO_BACKEND =
  'A unit test has no backend and fakes none: give the presentational part its props and callbacks, or prove it in a Playwright spec.'

export default [
  {
    // Playwright's tests, and those a helper of theirs declares: a `*.test.ts` there is the unit suite's.
    files: ['tests/**/*.ts'],
    ignores: ['tests/**/*.test.ts'],
    plugins: { app },
    rules: { 'app/reason-tag': 'error' },
  },
  {
    // The dashboard's code and the main app's do not import each other.
    files: ['src/**/*.{ts,tsx}'],
    plugins: { app },
    rules: { 'app/crossings': 'error' },
  },
  {
    // What measures a box does so by pilot-ui's piece. The template's segmented-tabs, which nothing draws,
    // has an observer of its own.
    files: ['src/**/*.{ts,tsx}'],
    ignores: ['src/components/primitives/segmented-tabs.tsx'],
    rules: { 'no-restricted-globals': ['error', noOwnObservers] },
  },
  {
    files: ['eslint.app.crossings-list.js'],
    plugins: { app },
    rules: { 'app/crossings-list': 'error' },
  },
  {
    // The unit tests (vitest.config.ts) and what they share. pilot-ui's testing/faults.ts holds the same
    // line as a test runs.
    files: ['src/**/*.{test,spec}.{ts,tsx}', 'src/testing/**/*.{ts,tsx}', 'tests/**/*.test.{ts,tsx}'],
    rules: {
      'react-refresh/only-export-components': 'off',
      // The query client, the API's client and hooks, the stream and the providers that fetch. The
      // API's types stay open: a test's data is typed by them.
      '@typescript-eslint/no-restricted-imports': [
        'error',
        {
          paths: [
            { name: '@tanstack/react-query', message: NO_BACKEND },
            { name: 'msw', message: NO_BACKEND },
            { name: '@/components/shared/linked-text', importNames: ['LinksProvider'], message: NO_BACKEND },
          ],
          patterns: [
            { group: ['**/lib/api/**'], allowTypeImports: true, message: NO_BACKEND },
            {
              group: [
                '**/providers',
                '**/providers/**',
                '**/contexts/auth-*',
                '**/contexts/deployment-*',
                '**/contexts/sse-*',
                '**/contexts/toast-context-provider',
                '**/lib/query-client',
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
