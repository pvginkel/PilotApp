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
    // The unit tests (vitest.config.ts). pilot-ui's testing/faults.ts holds the same line as a test runs.
    files: ['src/**/*.test.{ts,tsx}', 'tests/**/*.{ts,tsx}'],
    rules: { 'no-restricted-syntax': ['error', ...noStandIns] },
  },
]);
