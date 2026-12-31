import js from '@eslint/js';
import reactHooks from 'eslint-plugin-react-hooks';
import { noOwnObservers } from 'pilot-ui/lint';
import { noStandIns } from 'pilot-ui/testing/lint';
import globals from 'globals';
import tseslint from 'typescript-eslint';

export default tseslint.config([
  { ignores: ['node_modules', 'test-results'] },
  {
    files: ['**/*.{js,ts,tsx}'],
    extends: [js.configs.recommended, ...tseslint.configs.recommended],
    languageOptions: { ecmaVersion: 2022, globals: globals.browser },
    plugins: { 'react-hooks': reactHooks },
    rules: {
      ...reactHooks.configs.recommended.rules,
      '@typescript-eslint/no-explicit-any': 'off',
      'no-restricted-properties': [
        'error',
        { object: 'Date', property: 'now', message: 'Date.now() is reserved for real timestamps, by a documented disable comment.' },
      ],
      'no-restricted-globals': ['error', noOwnObservers],
    },
  },
  {
    // The unit tests (vitest.config.ts) and what they share, an app's tests among them that take it. pilot-ui's
    // testing/faults.ts holds the same line as a test runs.
    files: ['src/**/*.test.{ts,tsx}', '{src/testing,tests}/**/*.{ts,tsx}'],
    rules: {
      'no-restricted-imports': [
        'error',
        {
          name: '@tanstack/react-query',
          message: 'A unit test has no query client: give the part that draws its props and callbacks, or prove it in a Playwright spec of an app that takes the library.',
        },
      ],
      'no-restricted-syntax': ['error', ...noStandIns],
    },
  },
]);
