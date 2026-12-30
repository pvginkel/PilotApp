import { Linter } from 'eslint';
import { expect, test } from 'vitest';
import { noOwnObservers } from './lint.js';

const refused = (code: string) =>
  new Linter()
    .verify(code, { languageOptions: { globals: { ResizeObserver: 'readonly', window: 'readonly' } }, rules: { 'no-restricted-globals': ['error', noOwnObservers] } })
    .map(({ message }) => message);

test.each(['new ResizeObserver(fit)', 'new window.ResizeObserver(fit)', 'new globalThis.ResizeObserver(fit)', "typeof ResizeObserver === 'undefined'"])('%s is refused', (code) => {
  expect(refused(code)).toEqual([expect.stringMatching(/SizeObserver of pilot-ui/)]);
});

test.each(['new SizeObserver(fit)', 'new MutationObserver(fit)'])('%s is not', (code) => {
  expect(refused(code)).toEqual([]);
});
