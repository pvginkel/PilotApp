// This app's own ESLint blocks, flat config objects: eslint.config.js
// (template-owned) spreads this array after its own blocks, so a block here
// can add an app's rules or override the template's. This file is app-owned:
// copier writes it once and never updates it.

import reasonTag from './eslint.app.reason-tag.js'

export default [
  {
    // Playwright's tests, and those a helper of theirs declares.
    files: ['tests/**/*.ts'],
    plugins: { app: { rules: { 'reason-tag': reasonTag } } },
    rules: { 'app/reason-tag': 'error' },
  },
]
