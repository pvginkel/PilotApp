/**
 * The gold bar on a phone (F125, R26): a line per condition across the page's top, the screen and
 * its head under it, the home's as well; the badge's words on one line, cut where the width runs
 * out, a tap opening a flyout with the condition's whole line under the last line, which the next
 * tap closes, wherever it lands. That the lines come and go with the conditions, and what the week's
 * overrule in the flyout makes, is tests/shell/gold-bar.spec.ts's and quota-overrule.spec.ts's.
 */

import { useState } from 'react';
import { describe, expect, test } from 'vitest';
import { page, userEvent, type Locator } from 'vitest/browser';
import { HomeHeadFrame } from '@/components/shell/home-head';
import { PhoneBody } from '@/components/shell/phone-frame';
import { WindowFrame } from '@/components/shell/window-frame';
import type { Condition } from '@/hooks/use-conditions';
import { boxOf } from 'pilot-ui/testing/boxes';
import { stopClock } from 'pilot-ui/testing/clock';
import { FIVE_HOUR_HALT, OUTAGE, THAT_AFTERNOON, weekHalt } from '@/testing/conditions';
import { mount } from '@/testing/mount';
import { ShellKeys } from '@/testing/shell-keys';

const PHONE = { width: 390, height: 844 };
/** A phone's zoom until a step is picked, 107 %. */
const ZOOM = 32 / 30;
const WEEK = 'Halted at the week’s limit';
const FIVE_HOURS = 'Halted at the five-hour limit';

/** A home whose one control is a switch, low enough to lie clear of a flyout. */
function Home() {
  const [on, setOn] = useState(true);
  return (
    <div className="home">
      <HomeHeadFrame menu={null} />
      <div className="home-list" style={{ paddingTop: 400 }}>
        <button type="button" role="switch" aria-checked={on} onClick={() => setOn(!on)}>
          Send me alarms
        </button>
      </div>
    </div>
  );
}

/** The phone's page under these conditions. */
async function phone(...conditions: Condition[]) {
  stopClock(THAT_AFTERNOON);
  await page.viewport(PHONE.width, PHONE.height);
  const screen = await mount(
    <WindowFrame>
      <ShellKeys />
      <div className="screen-stack">
        <PhoneBody conditions={conditions} onOverrule={() => Promise.reject(new Error('An overrule was made'))} away={false}>
          <Home />
        </PhoneBody>
      </div>
    </WindowFrame>,
  );
  const bar = screen.getByTestId('shell.gold-bar');
  const flyout = screen.getByTestId('shell.gold-bar.popover');
  return {
    bar,
    line: (words: string) => bar.getByRole('button', { name: words, exact: true }),
    flyout,
    text: flyout.getByTestId('shell.gold-line.text'),
    centre: screen.getByTestId('shell.centre'),
    head: screen.getByTestId('shell.home-head'),
    alarms: screen.getByRole('switch'),
  };
}

const wordsOf = (line: Locator) => line.getByTestId('shell.gold-bar.line.words').element();

describe('The gold bar on a phone', () => {
  test('lies across the page’s top, the screen under it, the home’s head included; its whole line in the flyout a tap opens, which Esc closes', async () => {
    const { bar, line, flyout, text, centre, head } = await phone(OUTAGE);
    const strip = line('Controller unreachable');
    await strip.click();
    await expect.element(text).toHaveTextContent('The controller has been unreachable since 12:00. Nothing starts until it answers.');
    expect(flyout.getByRole('button').query()).toBeNull();
    await userEvent.keyboard('{Escape}');
    await expect.element(flyout).not.toBeInTheDocument();
    await expect.element(strip).toBeInViewport();

    const [own, middle, top] = [bar, centre, head].map(boxOf);
    expect(own).toMatchObject({ x: 0, y: 0, width: PHONE.width });
    expect(middle.y).toBeCloseTo(own.bottom, 0);
    expect(middle.width).toBe(PHONE.width);
    expect(top.y).toBeCloseTo(own.bottom, 0);
  });

  test('keeps each condition to one line, its words cut where the width runs out', async () => {
    const { line } = await phone(weekHalt(), FIVE_HOUR_HALT);
    const lines = [line(WEEK), line(FIVE_HOURS)];
    const boxes = () => lines.map(boxOf);
    const fits = (each: Locator) => wordsOf(each).scrollWidth <= wordsOf(each).clientWidth;
    // The words' one line, the line's 8px above and under it and its rule, at the phone's zoom.
    const oneLine = parseFloat(getComputedStyle(wordsOf(lines[0])).lineHeight);
    for (const box of boxes()) {
      expect(box).toMatchObject({ x: 0, width: PHONE.width });
      expect(box.height).toBeCloseTo((oneLine + 17) * ZOOM, 0);
    }
    const [first, second] = boxes();
    expect(second.y).toBeCloseTo(first.bottom, 0);
    expect(lines.map(fits)).toEqual([true, true]);

    // Narrower than its words: they are cut with an ellipsis, the line as high, its chevron inside it.
    await page.viewport(280, 700);
    await expect.poll(() => boxOf(lines[1]).width).toBe(280);
    expect(getComputedStyle(wordsOf(lines[1])).textOverflow).toBe('ellipsis');
    expect(fits(lines[1])).toBe(false);
    for (const box of boxes()) expect(box.height).toBeCloseTo(first.height, 0);
    expect(boxOf(lines[1].css('.chev')).right).toBeLessThanOrEqual(280 - 14);
  });

  test('opens a line’s flyout under the last line, within the page, the whole line and the week’s overrule in it, the lines as they stood', async () => {
    const { line, flyout, text } = await phone(weekHalt(), FIVE_HOUR_HALT);
    const boxes = () => [line(WEEK), line(FIVE_HOURS)].map(boxOf);
    const stood = boxes();
    await line(WEEK).click();
    await expect.element(line(WEEK)).toHaveAttribute('aria-expanded', 'true');
    await expect.element(text).toMatchTextContent(/^Work items have been halted at the week’s usage limit since 12:00\. 92% of the week’s quota is used\. .+ go on\.$/);
    await expect.element(flyout.getByRole('button')).toHaveTextContent('Go on to 97%');
    const own = boxOf(flyout);
    expect(own.x).toBeGreaterThanOrEqual(0);
    expect(own.right).toBeLessThanOrEqual(PHONE.width);
    expect(own.y).toBeGreaterThanOrEqual(stood[1].bottom);
    expect(boxes()).toEqual(stood);
  });

  test('closes its flyout on a tap on the other line, on the screen under it or on its own line, which does nothing else', async () => {
    const { line, flyout, text, alarms } = await phone(weekHalt(), FIVE_HOUR_HALT);
    const [week, fiveHour] = [line(WEEK), line(FIVE_HOURS)];
    await week.click();
    await expect.element(flyout).toBeVisible();
    await fiveHour.click();
    await expect.element(flyout).not.toBeInTheDocument();
    // The next opens that line's own, which has no button.
    await fiveHour.click();
    await expect.element(text).toMatchTextContent(/^Work items have been halted at the five-hour usage limit since 12:00\. 80% of the five-hour window’s quota is used\. .+ go on\.$/);
    expect(flyout.getByRole('button').query()).toBeNull();
    await expect.element(week).toHaveAttribute('aria-expanded', 'false');

    await alarms.click();
    await expect.element(flyout).not.toBeInTheDocument();
    await expect.element(alarms).toBeChecked();

    await fiveHour.click();
    await expect.element(flyout).toBeVisible();
    await fiveHour.click();
    await expect.element(flyout).not.toBeInTheDocument();
    await expect.element(fiveHour).toBeVisible();
  });
});
