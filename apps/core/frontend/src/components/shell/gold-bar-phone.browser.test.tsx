/**
 * The gold bar on a phone (F125): a line per condition across the page's top, over the head of the home and the app's
 * frame under it; its words on one line, cut where the width runs out; and a tap that opens a flyout with the whole line
 * under the last line, over all of that, which the next tap closes, wherever it lands. What a line and its flyout say is
 * gold-bar.browser.test.tsx's.
 */

import { boxOf } from 'pilot-ui/testing/boxes';
import { stopClock } from 'pilot-ui/testing/clock';
import { expect, test } from 'vitest';
import { page, userEvent, type Locator } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { HomeHead } from '@/components/shell/bars';
import { ClearLayer } from '@/components/shell/clear-layer';
import { Dimmed } from '@/components/shell/dimmed';
import { GoldBar } from '@/components/shell/gold-bar';
import { WindowFrame } from '@/components/shell/window-frame';
import type { Condition } from '@/lib/conditions';
import { AppPage, insideOf } from '@/testing/app-page';
import { FIVE_HOUR_HALT, OUTAGE, THAT_AFTERNOON, WEEK_HALT } from '@/testing/conditions';

const PHONE = { width: 390, height: 844 };
/** A phone's zoom until a step is picked, 107 %. */
const ZOOM = 32 / 30;

/** A phone's page under these conditions, an app's frame in it, and its modal dialog open where `dialog` says so. */
async function phone(...conditions: Condition[]) {
  stopClock(THAT_AFTERNOON);
  await page.viewport(PHONE.width, PHONE.height);
  const under = (dialog: boolean) => (
    <WindowFrame>
      <div className="own-part">
        <GoldBar conditions={conditions} onPress={() => Promise.reject(new Error('A button was pressed'))} />
        <HomeHead menu={null} />
      </div>
      <main className="screen">
        <AppPage />
        <ClearLayer />
      </main>
      {dialog && <Dimmed onPress={() => undefined} />}
    </WindowFrame>
  );
  const screen = await render(under(false));
  const bar = screen.getByTestId('shell.gold-bar');
  const frame = screen.getByTitle('Harbour');
  return {
    bar,
    line: (words: string) => bar.getByRole('button', { name: words, exact: true }),
    flyout: screen.getByTestId('shell.gold-bar.popover'),
    text: screen.getByTestId('shell.gold-line.text'),
    head: screen.getByTestId('shell.home-head'),
    frame,
    app: await insideOf(frame),
    openDialog: () => screen.rerender(under(true)),
  };
}

const wordsOf = (line: Locator) => line.getByTestId('shell.gold-bar.line.words').element();

/** What a press on the middle of the flyout would land on. */
function underTheMiddle(flyout: Locator): Element | null {
  const { x, y, width, height } = flyout.element().getBoundingClientRect();
  return document.elementFromPoint(x + width / 2, y + height / 2);
}

test('lies across the page’s top, the head of the home and the app’s frame under it', async () => {
  const { bar, head, frame } = await phone(OUTAGE);
  const [own, top, app] = [bar, head, frame].map(boxOf);
  expect(own).toMatchObject({ x: 0, y: 0, width: PHONE.width });
  expect(own.height).toBeGreaterThan(30);
  expect(top.y).toBeCloseTo(own.bottom, 0);
  expect(app.y).toBeCloseTo(top.bottom, 0);
  expect(app.bottom).toBeCloseTo(PHONE.height, 0);
});

test('takes no room while nothing holds', async () => {
  const { bar, head } = await phone();
  expect(boxOf(bar).height).toBe(0);
  expect(boxOf(head).y).toBe(0);
});

test('keeps each condition to one line, its words cut where the width runs out', async () => {
  const { line } = await phone(WEEK_HALT, FIVE_HOUR_HALT);
  const lines = [line(WEEK_HALT.words), line(FIVE_HOUR_HALT.words)];
  const fits = (each: Locator) => wordsOf(each).scrollWidth <= wordsOf(each).clientWidth;
  // The words' one line, the line's 8px above and under it and its rule, at the phone's zoom.
  const oneLine = parseFloat(getComputedStyle(wordsOf(lines[0])).lineHeight);
  const [first, second] = lines.map(boxOf);
  for (const box of [first, second]) {
    expect(box).toMatchObject({ x: 0, width: PHONE.width });
    expect(box.height).toBeCloseTo((oneLine + 17) * ZOOM, 0);
  }
  expect(second.y).toBeCloseTo(first.bottom, 0);
  expect(lines.map(fits)).toEqual([true, true]);

  // Narrower than its words: they are cut with an ellipsis, the line as high, its chevron inside it.
  await page.viewport(280, 700);
  await expect.poll(() => boxOf(lines[1]).width).toBe(280);
  expect(getComputedStyle(wordsOf(lines[1])).textOverflow).toBe('ellipsis');
  expect(fits(lines[1])).toBe(false);
  for (const each of lines) expect(boxOf(each).height).toBeCloseTo(first.height, 0);
  expect(boxOf(lines[1].css('.chev')).right).toBeLessThanOrEqual(280 - 14);
});

test('opens a line’s flyout under the last line, within the page and over the head and the frame, the lines as they stood', async () => {
  const { line, flyout, text, head } = await phone(WEEK_HALT, FIVE_HOUR_HALT);
  const boxes = () => [WEEK_HALT, FIVE_HOUR_HALT].map(({ words }) => boxOf(line(words)));
  const stood = boxes();
  await line(WEEK_HALT.words).click();
  await expect.element(line(WEEK_HALT.words)).toHaveAttribute('aria-expanded', 'true');
  await expect.element(text).toMatchTextContent(/^Work items have been halted at the week’s usage limit since 12:00\. /);
  const own = boxOf(flyout);
  expect(own.x).toBeGreaterThanOrEqual(0);
  expect(own.right).toBeLessThanOrEqual(PHONE.width);
  expect(own.y).toBeGreaterThanOrEqual(stood[1].bottom);
  expect(own.bottom).toBeGreaterThan(boxOf(head).bottom);
  expect(flyout.element().contains(underTheMiddle(flyout))).toBe(true);
  expect(boxes()).toEqual(stood);
});

test('closes its flyout on Esc and on a tap on the other line, on its own or over the frame, which does nothing else', async () => {
  const { line, flyout, text, frame, app } = await phone(WEEK_HALT, FIVE_HOUR_HALT);
  const [week, fiveHour] = [line(WEEK_HALT.words), line(FIVE_HOUR_HALT.words)];
  await week.click();
  await expect.element(flyout).toBeVisible();
  await fiveHour.click();
  await expect.element(flyout).not.toBeInTheDocument();
  // The next opens that line's own.
  await fiveHour.click();
  await expect.element(text).toMatchTextContent(/^Work items have been halted at the five-hour usage limit/);
  await expect.element(week).toHaveAttribute('aria-expanded', 'false');
  await fiveHour.click();
  await expect.element(flyout).not.toBeInTheDocument();

  await fiveHour.click();
  await expect.element(flyout).toBeVisible();
  await userEvent.keyboard('{Escape}');
  await expect.element(flyout).not.toBeInTheDocument();

  await fiveHour.click();
  await expect.element(flyout).toBeVisible();
  const { x, y, width, height } = frame.element().getBoundingClientRect();
  await userEvent.click(document.elementFromPoint(x + width / 2, y + height - 40)!, { position: { x: width / 2, y: height - 40 } });
  await expect.element(flyout).not.toBeInTheDocument();
  expect(app.heard).toEqual([]);
});

test('lies under the dimming of an app’s modal dialog, its open flyout too', async () => {
  const { line, flyout, openDialog } = await phone(OUTAGE);
  await line(OUTAGE.words).click();
  await expect.element(flyout).toBeVisible();
  await openDialog();
  const dimmed = document.querySelector('[data-testid="shell.dimmed"]');
  const { x, y, width, height } = line(OUTAGE.words).element().getBoundingClientRect();
  expect(document.elementFromPoint(x + width / 2, y + height / 2)).toBe(dimmed);
  expect(flyout.element().contains(underTheMiddle(flyout))).toBe(false);
});
