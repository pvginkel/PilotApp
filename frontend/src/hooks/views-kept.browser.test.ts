/**
 * The views an entry shows on a phone, bottom to top, by their paths within the project (F98.4,
 * use-phone-tab.ts): the same at each of the project's addresses, its id's and its own, and so where
 * a browser kept them by their addresses (P-261). The path a view lies on is what an attachment's
 * link goes Back by (document-link.browser.test.tsx); that a reload keeps the views and Back takes
 * them off is tests/projects/phone-views.spec.ts's.
 */

import type { HistoryState, ParsedLocation } from '@tanstack/react-router';
import { expect, test } from 'vitest';
import { shownAt } from '@/hooks/use-phone-tab';

const ID = '00000000-0000-4000-8000-0000000000a1';
const TRIP = '00000000-0000-4000-8000-000000000001';
const NOTES = '00000000-0000-4000-8000-0000000000c1';
/** The attachment as its chip in the document's view opens it, at the project's own address. */
const NOTES_PATH = `documents/${TRIP}/attachments/${NOTES}`;

/** The entry at `pathname`, the `index`th of the browser's history, by what it keeps. */
const entry = (pathname: string, index: number, state: HistoryState = {}): ParsedLocation => ({
  href: pathname,
  publicHref: pathname,
  pathname,
  search: {},
  searchStr: '',
  hash: '',
  external: false,
  state: { ...state, key: `entry-${index}`, __TSR_key: `entry-${index}`, __TSR_index: index },
});

test.each([
  ['reached at the project’s id', `/projects/${ID}/documents/${TRIP}`, `documents/${TRIP}`],
  ['opened at one of its blocks', `/projects/camping/items/${TRIP}/blocks/A2`, `items/${TRIP}/blocks/A2`],
  ['opened at its block’s link', '/projects/camping/items/1-the-trip/blocks/A2-pack-the-stove', 'items/1-the-trip/blocks/A2-pack-the-stove'],
])('a document’s view %s lies under its attachment, opened from it at the project’s own address', (_, at, path) => {
  const document = shownAt(entry(at, 1), true, null);
  expect(document.views).toEqual([path]);
  const attachment = shownAt(entry(`/projects/camping/${NOTES_PATH}`, 2), true, document);
  expect(attachment.views).toEqual([path, NOTES_PATH]);
});

test('views kept by their addresses are read as their paths, each still over the one under it', () => {
  const phoneViews = [`/projects/${ID}/documents/${TRIP}`, `/projects/${ID}/${NOTES_PATH}`];
  const { views, unsaid, over } = shownAt(entry(`/projects/camping/${NOTES_PATH}`, 3, { phoneViews }), true, null);
  expect(views).toEqual([`documents/${TRIP}`, NOTES_PATH]);
  expect(unsaid).toBeNull();
  expect(over).toBe(2);
});
