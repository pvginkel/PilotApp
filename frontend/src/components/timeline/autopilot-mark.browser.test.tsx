/**
 * The auto pilot mark (F4.4) on a document's confirmations the switch would answer: in each one's
 * head beside its kind, inline and opened, and on a document's card a chip counting them. In a
 * confirmation card's head it is item-head.browser.test.tsx's, which confirmations carry it
 * may-take.test.ts's.
 */

import { expect, test } from 'vitest';
import type { Locator } from 'vitest/browser';
import type { BodyPart } from '@/hooks/use-timeline';
import { boxOf, textsOf } from '@/testing/boxes';
import { documentIn, inline } from '@/testing/document';
import { boxOfItem } from '@/testing/item-box';
import { drawn } from '@/testing/item-line';
import { mount } from '@/testing/mount';
import { OnTimeline } from '@/testing/on-timeline';
import { documentOf, sheetOf } from '@/testing/sheet';
import { because, block, confirmation, prose } from '@/testing/timeline';

const HANDLES_THIS = 'Auto pilot will handle this for you';
const HANDLES_THESE = 'Auto pilot will handle these for you';
/** Its confirmation asks under auto pilot too. */
const IRREVERSIBLE = because('irreversible', true);

/** A release's text: a confirmation for each reason, then a question. */
const release = (...reasons: ReturnType<typeof because>[]): BodyPart[] => [
  prose('The tag is cut and the notes are written.'),
  ...reasons.map((each, index): BodyPart => ({ type: 'block', block: confirmation({ id: `C${index + 1}`, because: each }) })),
  { type: 'block', block: block({ id: 'Q1', kind: 'question' }) },
];

/** Auto pilot's icon in `mark`: Pilot's mark, masked by a cut-out its own mask defines, and the filled bolt. */
function expectAutopilotIcon(mark: Locator) {
  const icons = mark.css('svg').elements();
  expect(icons).toHaveLength(1);
  const masked = icons[0].querySelector('g[mask]')!;
  const id = /^url\(#(.+)\)$/.exec(masked.getAttribute('mask')!)![1];
  expect(document.querySelectorAll(`mask[id="${id}"]`)).toHaveLength(1);
  expect(icons[0].querySelector(`mask[id="${id}"]`)).not.toBeNull();
  expect(masked.querySelectorAll('path')).toHaveLength(3);
  expect(icons[0].querySelector(':scope > path')!.getAttribute('fill')).toBe('currentColor');
}

test('stands in a confirmation block’s head beside its kind, in a document inline and opened', async () => {
  const document = inline({ title: 'The release', body: release(because('auto-pilot-off'), IRREVERSIBLE) });
  const markOf = (panel: Locator) => panel.getByTestId('timeline.block.autopilot-mark');
  const { screen, root } = await boxOfItem(document, { autopilotOff: true });
  const { blockAt } = documentIn(root);
  const { root: push, kind } = blockAt('C1');

  await expect.element(markOf(push)).toBeVisible();
  await expect.element(markOf(push)).toHaveAttribute('title', HANDLES_THIS);
  expectAutopilotIcon(markOf(push));
  const gap = boxOf(markOf(push)).left - boxOf(kind).right;
  expect(gap).toBeGreaterThan(0);
  expect(gap).toBeLessThan(12);
  await expect.element(markOf(blockAt('C2').root)).not.toBeInTheDocument();
  await expect.element(markOf(blockAt('Q1').root)).not.toBeInTheDocument();
  await expect.element(root.getByTestId('timeline.item.autopilot-mark')).not.toBeInTheDocument();
  await screen.unmount();

  const { block: opened } = await sheetOf({ data: documentOf(document), project: { autopilotOff: true } });
  await expect.element(markOf(opened('C1').root)).toBeVisible();
  await expect.element(markOf(opened('C1').root)).toHaveAttribute('title', HANDLES_THIS);
  await expect.element(markOf(opened('C2').root)).not.toBeInTheDocument();
});

test('stands on a document’s card as a grey chip beside the counts, its count and its hover', async () => {
  const long = (id: string, ...reasons: ReturnType<typeof because>[]) => inline({ id, title: 'The long release', body: release(...reasons), word_count: 170 });
  const screen = await mount(
    <OnTimeline autopilotOff>
      {drawn(long('two', because('auto-pilot-off'), because('rider'), IRREVERSIBLE))}
      {drawn(long('one', because('rider')))}
      {drawn(long('none', IRREVERSIBLE))}
    </OnTimeline>,
  );
  const cardOf = (id: string) => {
    const root = screen.css(`[data-item-id="${id}"]`);
    return { chip: root.getByTestId('timeline.item.autopilot-chip'), counts: root.getByTestId('timeline.item.count') };
  };

  const { chip, counts } = cardOf('two');
  await expect.element(chip).toHaveTextContent('2 auto pilot may take');
  await expect.element(chip).toHaveAttribute('title', HANDLES_THESE);
  await expect.element(chip).toHaveClass('chip');
  expectAutopilotIcon(chip);
  expect(getComputedStyle(chip.element()).cursor).toBe('help');
  expect(chip.element().previousElementSibling).toBe(counts.last().element());
  expect(textsOf(counts)).toEqual(['3 decisions', '1 question']);

  await expect.element(cardOf('one').chip).toHaveTextContent('1 auto pilot may take');
  await expect.element(cardOf('one').chip).toHaveAttribute('title', HANDLES_THIS);
  expect(textsOf(cardOf('none').counts)).toEqual(['1 decision', '1 question']);
  await expect.element(cardOf('none').chip).not.toBeInTheDocument();
});
