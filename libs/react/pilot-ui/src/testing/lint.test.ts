import { Linter } from 'eslint';
import { expect, test } from 'vitest';
import { noStandIns } from './lint.js';

const refused = (code: string) =>
  new Linter().verify(code, { rules: { 'no-restricted-syntax': ['error', ...noStandIns] } }).map(({ message }) => message);

test.each([
  ["vi.mock('./tents')", /^No vi\.mock\(\)/],
  ["vi.doMock('./tents')", /^No vi\.mock\(\)/],
  ["vi.stubGlobal('tents', [])", /^No vi\.mock\(\)/],
  ['vi.useFakeTimers()', /stopClock\(\)/],
  ['vi.advanceTimersByTime(333)', /stopClock\(\)/],
  ["vi.spyOn(window, 'fetch')", /has no backend/],
  ["Object.defineProperty(window, 'EventSource', { value: null })", /has no backend/],
  ['window.fetch = () => null', /has no backend/],
  ["window['EventSource'] = null", /has no backend/],
])('%s is refused in a test', (code, says) => {
  expect(refused(code)).toEqual([expect.stringMatching(says)]);
});

test.each(['vi.fn()', "vi.spyOn(navigator.clipboard, 'writeText')", "fetch('/tents.json')"])('%s is not', (code) => {
  expect(refused(code)).toEqual([]);
});
