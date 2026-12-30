import js from '@eslint/js';
import reactHooks from 'eslint-plugin-react-hooks';
import globals from 'globals';
import tseslint from 'typescript-eslint';
import { noOwnObservers } from './src/lint.js';
import { noStandIns } from './src/testing/lint.js';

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
    },
  },
  {
    // One piece measures a box, and passes over one without a size: measure.ts.
    files: ['**/*.{js,ts,tsx}'],
    ignores: ['src/measure.ts'],
    rules: { 'no-restricted-globals': ['error', noOwnObservers] },
  },
  {
    // The unit tests (vitest.config.ts) and what they share, an app's tests among them that take it.
    files: ['src/**/*.test.{ts,tsx}', '{src/testing,tests}/**/*.{ts,tsx}'],
    rules: { 'no-restricted-syntax': ['error', ...noStandIns] },
  },
]);
