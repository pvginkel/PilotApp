/**
 * An open item's fold on the timeline (F12.3): the kind in its head is the button that folds it in
 * its place, to its head and about three lines, the last fading out, everything in it taking
 * nothing; a press or Enter anywhere on it unfolds it, the focus following this browser's own
 * press. Every open box folds, and no done line, nor the opening; an archived project's items keep
 * their folds and take no press. A finger's fold is item-fold.touch.test.tsx's, a folded item's
 * address timeline-fold.browser.test.tsx's, and that the fold is the record's, live on every page,
 * tests/timeline/fold.spec.ts's.
 */

import type { ComponentProps } from 'react';
import { describe, expect, test, vi } from 'vitest';
import { userEvent, type Locator } from 'vitest/browser';
import type { TimelineItem } from '@/hooks/use-timeline';
import { boxOf } from 'pilot-ui/testing/boxes';
import { inline, PITCH, section, TENT, VAN } from '@/testing/document';
import { feedOf } from '@/testing/feed';
import { ADA, type InProject } from '@/testing/on-timeline';
import { block, confirmation, done, item, option, prose, timeline, wait, work } from '@/testing/timeline';
import { writes } from '@/testing/writes';

const LONG = Array.from({ length: 12 }, (_, index) => `Paragraph ${index + 1}: tie the tent down before the wind turns.`).join('\n\n');
const storm = item({ kind: 'notice', title: 'Storm tonight', body: [prose(LONG)] });

/** What the read holds beside the item. */
type Over = Parameters<typeof timeline>[1];

/** The item on its project's timeline, by the parts a fold puts away, and `press`, what its fold and its unfold write; any other write fails the test. */
async function onFeed(which: TimelineItem, over: Over = {}, project: Omit<ComponentProps<typeof InProject>, 'children'> = {}) {
  const press = { fold: vi.fn(() => Promise.resolve()), unfold: vi.fn(() => Promise.resolve()) };
  const read = (folded: boolean) => ({ data: timeline([{ ...which, folded }], over) });
  const { item: box, redraw } = await feedOf({ ...read(which.folded), writes: writes(press), project });
  const root = box(which.id);
  return {
    press,
    root,
    fold: root.getByTestId('timeline.item.fold'),
    kind: root.getByTestId('timeline.item.kind'),
    title: root.getByTestId('timeline.item.title'),
    discuss: root.getByTestId('timeline.item.discuss'),
    read: root.getByTestId('timeline.item.read'),
    /** Draws the next read, the item folded or not. */
    redraw: (folded: boolean) => redraw(read(folded)),
  };
}

const heightOf = (locator: Locator) => boxOf(locator).height;

/** Whether the control takes the focus when given it: one under a fold, inert, takes none. */
function takesFocus(control: Locator): boolean {
  const element = control.element() as HTMLElement;
  element.focus();
  return document.activeElement === element;
}

test('the kind in its head folds it to its head and about three lines, the last fading out; folded, a press on it, on its kind too, unfolds it', async () => {
  const { press, root, fold, kind, title, redraw } = await onFeed(storm);
  const pointer = (locator: Locator) => getComputedStyle(locator.element()).cursor === 'pointer';

  expect(kind.element().tagName).toBe('BUTTON');
  await expect.element(kind).toHaveTextContent('Notice');
  await expect.element(kind).toHaveAttribute('title', 'Fold, for everyone');
  await expect.element(kind).toHaveAttribute('aria-expanded', 'true');
  expect(pointer(kind)).toBe(true);
  await expect.element(root).toHaveAttribute('data-folded', 'false');
  await expect.element(root).not.toHaveAttribute('role');
  const whole = heightOf(root);

  await kind.click();
  expect(press.fold.mock.calls).toEqual([[storm.id]]);
  await redraw(true);
  await expect.element(root).toHaveAttribute('data-folded', 'true');
  await expect.element(root).toHaveClass('folded');
  await expect.element(root).toHaveAttribute('role', 'button');
  await expect.element(root).toHaveAttribute('aria-expanded', 'false');
  await expect.element(root).toHaveAttribute('title', 'Unfold');
  expect(pointer(root)).toBe(true);
  await expect.element(fold).toHaveAttribute('inert', '');
  // Its head, its title and one line of its text more, the box's padding with them.
  const folded = heightOf(root);
  expect(folded).toBeLessThan(whole / 2);
  expect(folded).toBeGreaterThan(80);
  expect(folded).toBeLessThan(140);
  await expect.element(kind).toBeVisible();
  await expect.element(title).toBeVisible();
  // The body fades out to its foot, and its title's margin is dropped.
  const { maskImage, overflow } = getComputedStyle(fold.css('.item-body').element());
  expect(maskImage).toContain('linear-gradient');
  expect(overflow).toBe('hidden');
  expect(getComputedStyle(title.element()).marginBottom).toBe('0px');

  // A press on its kind, drawn and inert, is a press on the box, and neither folds it again nor marks it.
  await root.click({ position: { x: boxOf(kind).left - boxOf(root).left + 4, y: 20 } });
  expect(press.unfold.mock.calls).toEqual([[storm.id]]);
  expect(press.fold).toHaveBeenCalledTimes(1);
  await redraw(false);
  await expect.element(root).toHaveAttribute('data-folded', 'false');
  await expect.element(fold).not.toHaveAttribute('inert');
  await expect.element(root).not.toHaveAttribute('role');
  await expect.element(root).toHaveAttribute('data-state', 'open');
  expect(heightOf(root)).toBe(whole);
});

test('a control under the fold takes nothing: a press where Discuss stands unfolds it, and marks and quotes nothing', async () => {
  const discuss = vi.fn();
  const at = await onFeed({ ...storm, body: [prose('Tie the tent down.')] }, {}, { discuss });

  await at.kind.click();
  await at.redraw(true);
  // Its controls are drawn, and none takes the focus.
  for (const control of [at.kind, at.discuss, at.read]) {
    await expect.element(control).toBeInTheDocument();
    expect(takesFocus(control)).toBe(false);
  }

  // The mouse on the item shows Discuss, inert.
  await at.root.hover();
  await expect.element(at.discuss).toBeVisible();
  const [box, button] = [boxOf(at.root), boxOf(at.discuss)];
  await at.root.click({ position: { x: button.left + button.width / 2 - box.left, y: button.top + button.height / 2 - box.top } });
  expect(at.press.unfold.mock.calls).toEqual([[storm.id]]);
  expect(discuss).not.toHaveBeenCalled();
  await at.redraw(false);
  await expect.element(at.root).toHaveAttribute('data-state', 'open');
  await expect.element(at.read).toBeEnabled();
});

test('Enter on the kind folds it, the focus on the box; Enter on the box unfolds it, the focus on its kind again, and Space does as Enter', async () => {
  const { press, root, kind, redraw } = await onFeed(item({ body: [{ type: 'block', block: TENT }] }));

  (kind.element() as HTMLElement).focus();
  await userEvent.keyboard('{Enter}');
  expect(press.fold).toHaveBeenCalledTimes(1);
  await redraw(true);
  await expect.element(root).toHaveFocus();

  await userEvent.keyboard('{Enter}');
  expect(press.unfold).toHaveBeenCalledTimes(1);
  await redraw(false);
  await expect.element(kind).toHaveFocus();

  await userEvent.keyboard('{Enter}');
  expect(press.fold).toHaveBeenCalledTimes(2);
  await redraw(true);
  await userEvent.keyboard(' ');
  expect(press.unfold).toHaveBeenCalledTimes(2);
});

describe('Every open box', () => {
  const DISCUSS = ['timeline.item.discuss'];
  const question = item({ kind: 'archive_question', title: 'Archive the project?', body: [{ type: 'block', block: block({ options: [option('Archive'), option('Keep')] }) }] });

  interface OpenBox {
    what: string;
    kind: string;
    which: TimelineItem;
    /** What takes nothing under its fold, by their test ids. */
    controls: string[];
    over?: Over;
  }
  const BOXES: OpenBox[] = [
    { what: 'a decision', kind: 'Decision', which: item({ body: [{ type: 'block', block: TENT }] }), controls: DISCUSS },
    { what: 'a question', kind: 'Question', which: item({ kind: 'question', title: 'Which lake?', body: [{ type: 'block', block: PITCH }] }), controls: DISCUSS },
    { what: 'an action', kind: 'Action', which: item({ kind: 'action', title: 'Book the van', body: [{ type: 'block', block: VAN }] }), controls: DISCUSS },
    { what: 'a confirmation', kind: 'Confirm', which: item({ kind: 'confirmation', title: 'Push it?', body: [prose('The tag is cut.'), { type: 'block', block: confirmation() }] }), controls: DISCUSS },
    { what: 'a document inline', kind: 'Document · 2', which: inline({ body: [...section('Which tent?', TENT), ...section('Where do we pitch?', PITCH)] }), controls: DISCUSS },
    { what: 'a review’s card', kind: 'Review', which: item({ kind: 'review', title: 'The plan', body: [prose('Read the plan through.')], word_count: 4, read_minutes: 1 }), controls: DISCUSS },
    { what: 'a wait', kind: 'Wait', which: item({ kind: 'timed_wait', form: 'wait', title: 'The site opens', wait: wait() }), controls: DISCUSS },
    {
      what: 'a work item, its Stop and its session log put away with it',
      kind: 'Work',
      which: item({ kind: 'work', form: 'work', title: 'Surveying the camp', work: work() }),
      controls: ['timeline.work.stop', 'timeline.work.session-log'],
    },
    {
      what: 'the archive question, under a finished project’s end',
      kind: 'Question',
      which: question,
      controls: ['timeline.archive-question.archive', 'timeline.archive-question.keep'],
      over: { finished_at: '2026-10-20T10:00:00Z', archive_question: question.id },
    },
  ];

  test.each(BOXES)('folds and unfolds, its controls taking nothing meanwhile: $what', async ({ kind: label, which, controls, over }) => {
    const { press, root, fold, kind, redraw } = await onFeed(which, over);
    await expect.element(kind).toHaveTextContent(label);
    expect(kind.element().tagName).toBe('BUTTON');

    await kind.click();
    expect(press.fold.mock.calls).toEqual([[which.id]]);
    await redraw(true);
    await expect.element(root).toHaveAttribute('data-folded', 'true');
    await expect.element(fold).toHaveAttribute('inert', '');
    for (const control of controls) expect(takesFocus(root.getByTestId(control))).toBe(false);

    await root.click();
    expect(press.unfold.mock.calls).toEqual([[which.id]]);
    await redraw(false);
    await expect.element(root).toHaveAttribute('data-folded', 'false');
    for (const control of controls) await expect.element(root.getByTestId(control)).toBeEnabled();
  });

  test('and no done line, nor the opening, has a fold', async () => {
    const opening = item({ id: 'opening', kind: 'opening', title: 'The trip', body: null, author: ADA, words: 'Plan the camping trip.' });
    const { item: box } = await feedOf({ data: timeline([opening, { ...storm, done: done({ cause: 'marked', by: ADA }) }]) });
    const line = box(storm.id);

    await expect.element(line).toHaveAttribute('data-state', 'done');
    await expect.element(line).toHaveAttribute('data-folded', 'false');
    expect(line.getByTestId('timeline.item.kind').query()).toBeNull();
    expect(line.css('button.kind').query()).toBeNull();
    await expect.element(box('opening')).toBeVisible();
    expect(box('opening').css('button.kind').query()).toBeNull();
    await expect.element(box('opening')).not.toHaveAttribute('data-folded');
  });
});

test('an archived project’s item keeps its fold and takes no press, its kind no button', async () => {
  const folded = await onFeed({ ...storm, folded: true }, {}, { archived: true });
  await expect.element(folded.root).toHaveAttribute('data-folded', 'true');
  await expect.element(folded.fold).toHaveAttribute('inert', '');
  await expect.element(folded.root).not.toHaveAttribute('role');
  await expect.element(folded.root).not.toHaveAttribute('tabindex');
  expect(getComputedStyle(folded.root.element()).cursor).not.toBe('pointer');

  await folded.redraw(false);
  expect(folded.kind.element().tagName).toBe('SPAN');
  await expect.element(folded.kind).toHaveTextContent('Notice');
});
