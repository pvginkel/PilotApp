/**
 * The timeline's feed in a page that is hidden and shown again: at its end on what came meanwhile, or at what
 * the reader was reading, however high what stands above it is by then, and what is open above it counted as
 * it stands. Where it opens and what it follows in a page in sight is timeline.browser.test.tsx's, and what
 * the count takes timeline-urgent.browser.test.tsx's.
 */

import { describe, expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { putUnsentText } from '@/hooks/use-unsent-text';
import { boxOf } from 'pilot-ui/testing/boxes';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { feedOf } from '@/testing/feed';
import { ADA } from '@/testing/on-timeline';
import { block, done, item, prose, timeline } from '@/testing/timeline';

const opening = item({ id: 'opening', kind: 'opening', title: 'The trip', body: null, author: ADA, words: 'Plan the camping trip.' });
const notice = (id: string) => item({ id, kind: 'notice', title: `Notice ${id}`, body: [prose('The suite is green.\n\nIt ran in nine minutes, and nothing was skipped.')] });
/** An opening and twelve notices, more than the window holds. */
const long = [opening, ...Array.from({ length: 12 }, (_, index) => notice(`n${index + 1}`))];
const frames = () => new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn)));

test('at its end it is there as the page is shown, on what came meanwhile, and follows on', async () => {
  const { item: box, fromEnd, redraw } = await feedOf({ data: timeline(long) });
  await expect.poll(fromEnd).toBeLessThan(2);
  await hidePage();
  await redraw({ data: timeline([...long, notice('later'), notice('last')]) });
  await showPage();
  expect(fromEnd()).toBeLessThan(2);
  await expect.element(box('last')).toBeInViewport();

  await redraw({ data: timeline([...long, notice('later'), notice('last'), notice('next')]) });
  await expect.element(box('next')).toBeInViewport();
  await expect.poll(fromEnd).toBeLessThan(2);
});

test('one that came meanwhile opens at its end', async () => {
  await hidePage();
  const { scrollTop, fromEnd } = await feedOf({ data: timeline(long) });
  await showPage();
  expect(scrollTop()).toBeGreaterThan(0);
  expect(fromEnd()).toBeLessThan(2);
});

test('it stands where the reader scrolled to right before, and does not follow what comes', async () => {
  const { root, fromEnd, scrollTop, redraw } = await feedOf({ data: timeline(long) });
  await expect.poll(fromEnd).toBeLessThan(2);
  await frames();
  root.element().scrollTop = 100;
  await hidePage();
  await redraw({ data: timeline([...long, notice('later')]) });
  await showPage();
  expect(scrollTop()).toBe(100);

  await redraw({ data: timeline([...long, notice('later'), notice('last')]) });
  await frames();
  expect(scrollTop()).toBe(100);
});

test('scrolled back to its end right before, it follows that again', async () => {
  const { root, item: box, fromEnd, scrollTo, redraw } = await feedOf({ data: timeline(long) });
  await scrollTo(100);
  root.element().scrollTop = root.element().scrollHeight;
  await hidePage();
  await showPage();
  await redraw({ data: timeline([...long, notice('later')]) });
  await expect.element(box('later')).toBeInViewport();
  await expect.poll(fromEnd).toBeLessThan(2);
});

test('its end put in place right before the page was hidden is no scroll of the reader’s', async () => {
  const { screen, fromEnd, redraw } = await feedOf({ data: timeline(long) });
  await expect.poll(fromEnd).toBeLessThan(2);
  await frames();
  // Hidden as the item is drawn and the end put in place for it, ahead of that scroll's event.
  const hidden = new Promise((done) => {
    const drawn = new MutationObserver(() => {
      drawn.disconnect();
      done(hidePage());
    });
    drawn.observe(screen.css('.feed-inner').element(), { childList: true });
  });
  await redraw({ data: timeline([...long, notice('later')]) });
  await hidden;
  await redraw({ data: timeline([...long, notice('later'), notice('last')]) });
  await showPage();
  expect(fromEnd()).toBeLessThan(2);
});

test('what is open above is counted as the page is shown, and no more meanwhile', async () => {
  await page.viewport(1280, 600);
  const ask = (id: string, answered = false) =>
    item({
      id,
      kind: 'question',
      title: `Ask ${id}`,
      body: [{ type: 'block', block: block({ id: 'Q1', kind: 'question', ...(answered && { answer: 'Yes', by: ADA, at: '2026-10-20T09:20:00Z' }) }) }],
      ...(answered && { done: done({ by: ADA }) }),
    });
  const lines = Array.from({ length: 24 }, (_, index) => ask(`answered${index}`, true));
  const drawn = (first: boolean) => timeline([opening, ask('first', first), ask('second'), ...lines, ask('last')]);
  const { screen, item: box, fromEnd, redraw } = await feedOf({ data: drawn(false) });
  const chip = screen.getByTestId('timeline.open-above');
  await expect.poll(fromEnd).toBeLessThan(2);
  await expect.element(chip).toHaveTextContent('2 open above');
  await expect.element(box('last')).toBeInViewport();

  await hidePage();
  expect(chip.element().textContent).toBe('2 open above');
  await redraw({ data: drawn(true) });
  expect(chip.element().textContent).toBe('2 open above');
  await showPage();
  await expect.element(chip).toHaveTextContent('1 open above');
});

describe('What is being read part way up', () => {
  const words = (count: number, of: string) => Array.from({ length: count }, (_, index) => `Line ${index + 1} of ${of}.`).join('\n\n');
  /** An ask over what is read, some 200 px high, or its line once it is answered. */
  const lake = (answered: boolean) =>
    item({
      id: 'lake',
      kind: 'question',
      title: 'Which lake?',
      body: [prose(words(3, 'the ask')), { type: 'block', block: block({ id: 'Q1', kind: 'question', ...(answered && { answer: 'The quiet one', by: ADA, at: '2026-10-20T09:20:00Z' }) }) }],
      ...(answered && { done: done({ by: ADA }) }),
    });
  const [asked, answered] = [timeline([opening, lake(false), ...long.slice(1)]), timeline([opening, lake(true), ...long.slice(1)])];

  /** The feed on `data`, scrolled until the item `id` stands `under` its top. */
  async function reading(data: typeof asked, id: string, under = 60) {
    const at = await feedOf({ data });
    await expect.poll(at.fromEnd).toBeLessThan(2);
    await frames();
    await at.scrollTo(at.scrollTop() + at.topOf(at.item(id)) - under);
    const top = () => at.topOf(at.item(id));
    expect(Math.abs(top() - under)).toBeLessThanOrEqual(1);
    return { ...at, top, stood: top() };
  }
  /** Long lines over what is read, which wrap in a narrow window. */
  const wordy = timeline([
    opening,
    ...Array.from({ length: 5 }, (_, index) => item({ id: `w${index}`, kind: 'notice', title: `Wordy ${index}`, body: [prose('We walk the north shore to the ridge and camp below it. '.repeat(8))] })),
    ...long.slice(1),
  ]);
  const stands = (top: number, at: number) => expect(Math.abs(top - at)).toBeLessThanOrEqual(1);

  test.each([
    { became: 'higher', from: answered, to: asked },
    { became: 'lower', from: asked, to: answered },
  ])('stands where it stood, what is above it $became by then', async ({ from, to }) => {
    const { top, stood, scrollTop, redraw } = await reading(from, 'n6');
    const scrolled = scrollTop();
    await hidePage();
    await redraw({ data: to });
    await showPage();
    stands(top(), stood);
    expect(Math.abs(scrollTop() - scrolled)).toBeGreaterThan(100);

    // And at the next hiding, with nothing scrolled between the two.
    await hidePage();
    await redraw({ data: from });
    await showPage();
    stands(top(), stood);
    // The ask's field has its height a frame later.
    await frames();
    stands(top(), stood);
    stands(scrollTop(), scrolled);
  });

  test('stands where it stood as near to the end as what went above it is high', async () => {
    const { item: box, root, topOf, fromEnd, redraw } = await feedOf({ data: asked });
    await expect.poll(fromEnd).toBeLessThan(2);
    await frames();
    // Read there over a hiding, which nothing came in and whose showing scrolls nothing.
    root.element().scrollTop -= 90;
    await hidePage();
    await showPage();
    const [stood, left] = [topOf(box('n12')), fromEnd()];
    await hidePage();
    await redraw({ data: answered });
    await showPage();
    stands(topOf(box('n12')), stood);
    stands(fromEnd(), left);
  });

  test('stands where it stood where the reader scrolled right before', async () => {
    const { root, top, stood, redraw } = await reading(answered, 'n6');
    root.element().scrollTop += 30;
    await hidePage();
    await redraw({ data: asked });
    await showPage();
    stands(top(), stood - 30);
  });

  test('stands where it stood within an item taller than the window, which grew over it', async () => {
    const tall = (first: number) => timeline([opening, item({ id: 'tall', kind: 'notice', title: 'The suite', body: [prose(words(first, 'the head')), prose(words(40, 'the log'))] }), ...long.slice(1)]);
    const { screen, item: box, root, topOf, fromEnd, scrollTop, redraw } = await feedOf({ data: tall(1) });
    await expect.poll(fromEnd).toBeLessThan(2);
    const line = screen.getByText('Line 20 of the log.');
    root.element().scrollTop += topOf(line) - 100;
    await frames();
    const [stood, scrolled] = [topOf(line), scrollTop()];
    expect(topOf(box('tall'))).toBeLessThan(0);
    expect(topOf(box('n1'))).toBeGreaterThan(boxOf(root).height);
    await hidePage();
    await redraw({ data: tall(6) });
    await showPage();
    stands(topOf(line), stood);
    expect(scrollTop() - scrolled).toBeGreaterThan(100);
  });

  test('stands where it stood as an item that is its line by then, what is above that higher', async () => {
    const data = (isAsked: boolean) => timeline([opening, ...long.slice(1, 4), item({ id: 'head', kind: 'notice', title: 'The suite', body: [prose(words(isAsked ? 1 : 6, 'the head'))] }), lake(!isAsked), ...long.slice(4)]);
    const { top, stood, item: box, redraw } = await reading(data(true), 'lake', -80);
    const { height } = boxOf(box('lake'));
    await hidePage();
    await redraw({ data: data(false) });
    await showPage();
    stands(top(), stood);
    expect(boxOf(box('lake')).height).toBeLessThan(height - 100);
  });

  test('stands where it stood in a window that is narrower by then, whose lines above it wrap', async () => {
    const { top, stood, scrollTop } = await reading(wordy, 'n6', 10);
    const scrolled = scrollTop();
    await hidePage();
    await page.viewport(700, 720);
    await showPage();
    stands(top(), stood);
    expect(scrollTop() - scrolled).toBeGreaterThan(50);
  });

  test('stands where it stood under the banner, what that lies over grown', async () => {
    const urgent = item({ id: 'urgent', kind: 'notice', title: 'Flood', body: [prose('The river rises.')], urgent: true });
    const data = (isAsked: boolean) => timeline([opening, ...long.slice(1, 4), lake(!isAsked), ...long.slice(4), urgent]);
    const { screen, top, stood, item: box, topOf, redraw } = await reading(data(false), 'n4', 62);
    const banner = screen.getByTestId('timeline.banner');
    await expect.element(banner).toBeVisible();
    // The ask's line lies under the banner whole.
    expect(topOf(box('lake')) + boxOf(box('lake')).height).toBeLessThanOrEqual(topOf(banner) + boxOf(banner).height);
    await hidePage();
    await redraw({ data: data(true) });
    await showPage();
    stands(top(), stood);
  });

  test('stands where it stood once a field that came over it meanwhile has its text’s height, a frame later', async () => {
    putUnsentText('lake/Q1/answer', 'The north shore,\nunder the trees,\nnot too far from the water,\nand near the shop.');
    const inSight = await reading(asked, 'n6');
    const height = boxOf(inSight.item('lake')).height;
    await inSight.screen.unmount();

    const { item: box, top, stood, redraw } = await reading(answered, 'n6');
    await hidePage();
    await redraw({ data: asked });
    await showPage();
    await expect.poll(() => boxOf(box('lake')).height).toBe(height);
    await frames();
    stands(top(), stood);
  });
});
