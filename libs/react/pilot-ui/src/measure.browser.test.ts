/** Measuring a box in a page that is hidden and shown again, under a wrapper with `display: none`, which gives an observer and a scroll's handler what a hidden frame gives them. */

import { describe, expect, onTestFinished, test, vi } from 'vitest';
import { hasSize, onceSized, SizeObserver } from './measure';

/** A page of its own on the test's, hidden and shown again as one, with the elements of `html` in it by their classes. */
function pageOf(html: string) {
  const page = document.createElement('div');
  page.innerHTML = html;
  document.body.append(page);
  return {
    part: (name: string) => page.querySelector<HTMLElement>(`.${name}`)!,
    hide: () => (page.style.display = 'none'),
    show: () => (page.style.display = ''),
  };
}

const sizeOf = ({ borderBoxSize: [{ inlineSize, blockSize }] }: ResizeObserverEntry) => `${inlineSize} x ${blockSize}`;
/** One call of an observer: each element it names by its class, with its border box. */
const said = (entries: ResizeObserverEntry[]) => entries.map((entry) => `${entry.target.className} ${sizeOf(entry)}`);

type Watching = Parameters<SizeObserver['observe']>;

/**
 * Watches the elements: what the piece hands on, call by call, and what the browser tells of the same
 * elements. The browser calls its observers in the order they were made, so that what the second has heard
 * the first has heard before, or passed over.
 */
function watch(...watched: Watching[]) {
  const heard: string[][] = [];
  const told: string[][] = [];
  const observer = new SizeObserver((entries) => heard.push(said(entries)));
  // eslint-disable-next-line no-restricted-globals -- the browser's own, which the piece is held against
  const browsers = new ResizeObserver((entries) => told.push(said(entries)));
  for (const [element, options] of watched) {
    observer.observe(element, options);
    browsers.observe(element, { box: options?.box });
  }
  onTestFinished(() => {
    observer.disconnect();
    browsers.disconnect();
  });
  return { heard, told, observer };
}

const BOX = '<div class="box" style="width: 200px; height: 100px"></div>';

/** A box that scrolls, with three lines in it, whose scrollbar takes none of their width. */
const LINES =
  '<div class="box" style="width: 200px; height: 100px; overflow: auto; scrollbar-width: none">' +
  ['one', 'two', 'three'].map((name) => `<div class="${name}" style="height: 60px"></div>`).join('') +
  '</div>';

describe('An observer', () => {
  test.each([
    { size: 'the size from before', width: '200px', then: 'box 200 x 100' },
    { size: 'another size', width: '300px', then: 'box 300 x 100' },
  ])('hears nothing as the page is hidden, and $size as it is shown again', async ({ width, then }) => {
    const { part, hide, show } = pageOf(BOX);
    const { heard, told } = watch([part('box')]);
    await expect.poll(() => told).toEqual([['box 200 x 100']]);
    expect(heard).toEqual([['box 200 x 100']]);

    hide();
    await expect.poll(() => told).toEqual([['box 200 x 100'], ['box 0 x 0']]);
    expect(heard).toEqual([['box 200 x 100']]);

    part('box').style.width = width;
    show();
    await expect.poll(() => told.length).toBe(3);
    expect(heard).toEqual([['box 200 x 100'], [then]]);
  });

  test('hears of an element without a size at first once it has one', async () => {
    const { part, hide, show } = pageOf(BOX);
    hide();
    const { heard, told } = watch([part('box')]);
    await expect.poll(() => told).toEqual([['box 0 x 0']]);
    show();
    await expect.poll(() => told.at(-1)).toEqual(['box 200 x 100']);
    expect(heard).toEqual([['box 200 x 100']]);
  });

  test('hears of a box with a width and no height, and of one with a height and no width', async () => {
    const { part } = pageOf(BOX);
    const { heard, told } = watch([part('box')]);
    await expect.poll(() => told.length).toBe(1);

    part('box').style.height = '0';
    await expect.poll(() => told.length).toBe(2);
    part('box').style.height = '100px';
    part('box').style.width = '0';
    await expect.poll(() => told.length).toBe(3);

    expect(heard).toEqual([['box 200 x 100'], ['box 200 x 0'], ['box 0 x 100']]);
  });

  test('hears of the box that it is asked to watch, its content’s unless another is named', async () => {
    const { part } = pageOf(BOX + BOX.replace('"box"', '"framed"'));
    for (const each of [part('box'), part('framed')]) each.style.boxSizing = 'content-box';
    const { heard, told } = watch([part('box')], [part('framed'), { box: 'border-box' }]);
    await expect.poll(() => told.length).toBe(1);

    for (const each of [part('box'), part('framed')]) each.style.padding = '10px';
    await expect.poll(() => told.length).toBe(2);
    expect(heard[1]).toEqual(['framed 220 x 120']);
  });

  test('has many elements, hears of those that change in one call, and of none that it let go', async () => {
    const { part } = pageOf(LINES);
    const { heard, told, observer } = watch([part('one')], [part('two')], [part('three')]);
    await expect.poll(() => told.length).toBe(1);
    expect(heard).toEqual([['one 200 x 60', 'two 200 x 60', 'three 200 x 60']]);

    observer.unobserve(part('two'));
    for (const name of ['one', 'two', 'three']) part(name).style.height = '80px';
    await expect.poll(() => told.length).toBe(2);
    expect(heard[1]).toEqual(['one 200 x 80', 'three 200 x 80']);

    observer.disconnect();
    for (const name of ['one', 'two', 'three']) part(name).style.height = '90px';
    await expect.poll(() => told.length).toBe(3);
    expect(heard.length).toBe(2);

    // Another start of the same observer.
    observer.observe(part('one'));
    await expect.poll(() => heard.length).toBe(3);
    expect(heard[2]).toEqual(['one 200 x 90']);
  });

  test('passes over the elements without a size alone, where one call tells of both', async () => {
    const { part } = pageOf(LINES);
    const { heard, told } = watch([part('one')], [part('two')]);
    await expect.poll(() => told.length).toBe(1);

    part('one').style.display = 'none';
    part('two').style.height = '80px';
    await expect.poll(() => told[1]).toEqual(['one 0 x 0', 'two 200 x 80']);
    expect(heard[1]).toEqual(['two 200 x 80']);
  });
});

describe('A call that an observer hands on', () => {
  /** What each call of an observer of the elements said of them: whether one was passed over until then. */
  function shownOf(...elements: HTMLElement[]) {
    const heard: boolean[] = [];
    const observer = new SizeObserver((_, shown) => heard.push(shown));
    for (const element of elements) observer.observe(element);
    const { told } = watch(...elements.map((element): Watching => [element]));
    onTestFinished(() => observer.disconnect());
    return { heard, told };
  }

  test('says so as the page is shown again, at the size from before or another, and of no change in sight', async () => {
    const { part, hide, show } = pageOf(BOX);
    const { heard, told } = shownOf(part('box'));
    await expect.poll(() => told.length).toBe(1);
    part('box').style.width = '300px';
    await expect.poll(() => told.length).toBe(2);
    expect(heard).toEqual([false, false]);

    for (const [width, calls] of [['300px', 4], ['200px', 6]] as const) {
      hide();
      await expect.poll(() => told.length).toBe(calls - 1);
      part('box').style.width = width;
      show();
      await expect.poll(() => told.length).toBe(calls);
    }
    part('box').style.width = '250px';
    await expect.poll(() => told.length).toBe(7);
    expect(heard).toEqual([false, false, true, true, false]);
  });

  test('says so of an element that had no size from the start', async () => {
    const { part, hide, show } = pageOf(BOX);
    hide();
    const { heard, told } = shownOf(part('box'));
    await expect.poll(() => told).toEqual([['box 0 x 0']]);
    show();
    await expect.poll(() => told.length).toBe(2);
    expect(heard).toEqual([true]);
  });

  test('says so as one comes back among others, and not of the others while it is gone', async () => {
    const { part } = pageOf(LINES);
    const { heard, told } = shownOf(part('one'), part('two'));
    await expect.poll(() => told.length).toBe(1);

    part('one').style.display = 'none';
    part('two').style.height = '80px';
    await expect.poll(() => told.length).toBe(2);
    part('one').style.display = '';
    part('two').style.height = '90px';
    await expect.poll(() => told.length).toBe(3);
    expect(heard).toEqual([false, false, true]);
  });
});

describe('Lines that are watched for their box', () => {
  /** The three lines in their box, each judged by it. */
  function watchLines() {
    const lines = pageOf(LINES);
    const { part } = lines;
    const judgedBy = part('box');
    return { ...lines, ...watch(...['one', 'two', 'three'].map((name): Watching => [part(name), { judgedBy }])) };
  }

  test.each([
    { goes: 'hidden', go: (line: HTMLElement) => (line.style.display = 'none') },
    { goes: 'taken out of the page', go: (line: HTMLElement) => line.remove() },
  ])('are heard of as one goes alone, $goes', async ({ go }) => {
    const { part, told, heard } = watchLines();
    await expect.poll(() => told.length).toBe(1);

    go(part('two'));
    await expect.poll(() => told.length).toBe(2);
    expect(heard[1]).toEqual(['two 0 x 0']);
  });

  test('are not as the whole page is hidden, and are as it is shown again', async () => {
    const { hide, show, told, heard } = watchLines();
    const all = ['one 200 x 60', 'two 200 x 60', 'three 200 x 60'];
    await expect.poll(() => told.length).toBe(1);

    hide();
    await expect.poll(() => told[1]).toEqual(['one 0 x 0', 'two 0 x 0', 'three 0 x 0']);
    expect(heard).toEqual([all]);

    show();
    await expect.poll(() => told.length).toBe(3);
    expect(heard).toEqual([all, all]);
  });

  test('go by their own size again once they are watched for no box', async () => {
    const { part, told, heard, observer } = watchLines();
    await expect.poll(() => told.length).toBe(1);

    observer.observe(part('two'));
    part('two').style.display = 'none';
    await expect.poll(() => told[1]).toEqual(['two 0 x 0']);
    expect(heard.length).toBe(1);
  });
});

describe('An element', () => {
  test('has a size while one side of its border box has, and none hidden or out of the page', () => {
    const { part, hide, show } = pageOf(BOX);
    const box = part('box');
    expect(hasSize(box)).toBe(true);
    hide();
    expect(hasSize(box)).toBe(false);
    show();

    box.style.height = '0';
    expect(hasSize(box)).toBe(true);
    box.style.width = '0';
    expect(hasSize(box)).toBe(false);
    // Its border alone.
    box.style.borderTop = '1px solid';
    expect(hasSize(box)).toBe(true);

    box.remove();
    expect(hasSize(box)).toBe(false);
  });

  test('has none where a scroll’s event that was on its way comes after the hiding, and its scroll again once it is shown', async () => {
    const { part, hide, show } = pageOf(LINES);
    const box = part('box');
    const events: { top: number; sized: boolean }[] = [];
    box.addEventListener('scroll', () => events.push({ top: box.scrollTop, sized: hasSize(box) }));

    box.scrollTop = 50;
    hide();
    await expect.poll(() => events).toEqual([{ top: 0, sized: false }]);
    show();
    expect({ top: box.scrollTop, sized: hasSize(box) }).toEqual({ top: 50, sized: true });
  });
});

describe('What waits for a size', () => {
  test('comes at once where there is one', () => {
    const { part } = pageOf(BOX);
    const then = vi.fn();
    onceSized(part('box'), then);
    expect(then).toHaveBeenCalledTimes(1);
  });

  test('comes as the element is shown, with its size, and one time alone', async () => {
    const { part, hide, show } = pageOf(BOX);
    const box = part('box');
    hide();
    const then = vi.fn(() => box.offsetWidth);
    onceSized(box, then);
    const { told } = watch([box]);
    await expect.poll(() => told).toEqual([['box 0 x 0']]);
    expect(then).not.toHaveBeenCalled();

    show();
    await expect.poll(() => told.length).toBe(2);
    expect(then.mock.results.map(({ value }) => value)).toEqual([200]);

    for (const [turn, tells] of [[hide, 3], [show, 4]] as const) {
      turn();
      await expect.poll(() => told.length).toBe(tells);
    }
    expect(then).toHaveBeenCalledTimes(1);
  });

  test('comes to an element that gets a border and a padding alone, or a width and no height', async () => {
    const { part, hide, show } = pageOf('<div class="framed" style="width: 0; height: 0; border: 1px solid"></div><div class="flat"></div>');
    hide();
    const then = vi.fn();
    onceSized(part('framed'), () => then('framed'));
    onceSized(part('flat'), () => then('flat'));
    const { told } = watch([part('framed')]);
    await expect.poll(() => told).toEqual([['framed 0 x 0']]);

    show();
    await expect.poll(() => then.mock.calls).toEqual([['framed'], ['flat']]);
  });

  test('never comes once it is called off', async () => {
    const { part, hide, show } = pageOf(BOX);
    hide();
    const then = vi.fn();
    const callOff = onceSized(part('box'), then);
    const { told } = watch([part('box')]);
    await expect.poll(() => told).toEqual([['box 0 x 0']]);
    callOff();

    show();
    await expect.poll(() => told.length).toBe(2);
    expect(then).not.toHaveBeenCalled();
  });
});
