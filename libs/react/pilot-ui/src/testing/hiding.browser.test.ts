import { expect, onTestFinished, test } from 'vitest';
import { hidePage, showPage } from './hiding';

/** A box on the page with a line in it that is taller, and what the page is told of the two: the box's sizes, and how far the box was scrolled as each event came. */
function boxOnPage() {
  const box = document.createElement('div');
  box.style.cssText = 'width: 200px; height: 100px; overflow: auto; scrollbar-width: none';
  box.innerHTML = '<div style="height: 500px"></div>';
  document.body.append(box);
  const told: string[] = [];
  // eslint-disable-next-line no-restricted-globals -- the browser's own, told of the 0 by 0 too
  const sizes = new ResizeObserver(([{ contentRect: { width, height } }]) => told.push(`${width} x ${height}`));
  sizes.observe(box);
  onTestFinished(() => sizes.disconnect());
  box.addEventListener('scroll', () => told.push(`scrolled to ${box.scrollTop}`));
  return { box, told };
}

test('a hidden page has told its observers and its scroll’s handler of it, and a shown one has its sizes and its scrolls again', async () => {
  const { box, told } = boxOnPage();
  await showPage();
  expect(told.splice(0)).toEqual(['200 x 100']);

  box.scrollTop = 50;
  await hidePage();
  // The two come in the order of the frame's moment that the page was hidden in.
  expect(told.splice(0).sort()).toEqual(['0 x 0', 'scrolled to 0']);
  expect(box.getBoundingClientRect().width).toBe(0);

  await showPage();
  expect(told).toEqual(['200 x 100']);
  expect(box.scrollTop).toBe(50);
});

test('a page may be hidden still as its test ends', async () => {
  await hidePage();
  expect(document.body.getClientRects()).toHaveLength(0);
});

test('and is shown there', () => {
  expect(document.body.getClientRects()).toHaveLength(1);
});
