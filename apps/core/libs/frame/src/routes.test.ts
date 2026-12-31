/** An app's address and the one of its own page for it (routes.ts), each way, and which addresses are the app's. */

import { expect, test } from 'vitest';
import { addressAt, isUnder, pageAt } from './routes';

const HARBOUR = { address: '/harbour', page: '/ui/harbour' };

test.each([
  ['/harbour', '/ui/harbour/'],
  ['/harbour?wind=W', '/ui/harbour/?wind=W'],
  ['/harbour#log', '/ui/harbour/#log'],
  ['/harbour/ships', '/ui/harbour/ships'],
  ['/harbour/ships/', '/ui/harbour/ships/'],
  ['/harbour/a%20ship/%7B7%7D?q=a+b&c=%C3%A9#log/{"line":%2012}', '/ui/harbour/a%20ship/%7B7%7D?q=a+b&c=%C3%A9#log/{"line":%2012}'],
])('%s has its page at %s, and that page leads back to it', (address, page) => {
  expect(pageAt(HARBOUR, address)).toBe(page);
  expect(addressAt(HARBOUR, page)).toBe(address);
});

test('An app’s address with a slash behind it has the same page', () => {
  expect(pageAt(HARBOUR, '/harbour/?wind=W')).toBe('/ui/harbour/?wind=W');
});

test.each(['/harbour', '/harbour/', '/harbour/ships/7', '/harbour?wind=W', '/harbour#log/{a}'])('%s is the harbour’s', (href) => {
  expect(isUnder('/harbour', href)).toBe(true);
});

test.each(['/', '/harbours', '/harbour-log#x', '/lighthouse/harbour', '/ui/harbour', '#/harbour'])('%s is not', (href) => {
  expect(isUnder('/harbour', href)).toBe(false);
});
