/**
 * The timeline's feed in a page that is hidden and shown again: at its end on what came meanwhile, where the
 * reader left it, and what is open above it counted as it stands. Where it opens and what it follows in a
 * page in sight is timeline.browser.test.tsx's, and what the count takes timeline-urgent.browser.test.tsx's.
 */

import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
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
