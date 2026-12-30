/**
 * The box of a project ready for its next step (F48.1, F48.3): a border, as wide as what it holds and
 * centred in its column, its button left of its muted line at the small size, above it on a phone, at
 * 743 px wide too; stuck, at the foot of the timeline, 12 px up, lifted by a shadow over what scrolls
 * under it, and at the timeline's end once scrolled there. When it stands is
 * src/components/projects/create-project.browser.test.tsx's and
 * src/components/timeline/project-ready.browser.test.tsx's, and that it comes live, the last of its chat
 * or timeline, tests/projects/create-project.spec.ts's.
 */

import { describe, expect, test } from 'vitest';
import { page, type Locator } from 'vitest/browser';
import { ReadyBox } from '@/components/shared/ready-box';
import { boxOf, scrolled } from 'pilot-ui/testing/boxes';
import { Transcript } from '@/testing/chat';
import { computedColour, coloursOf } from 'pilot-ui/testing/colours';
import { mount } from '@/testing/mount';
import { scaleOf } from '@/testing/prose';

const PHONE = { width: 390, height: 844 };
const PHONE_ZOOM = 32 / 30;

const Box = ({ stuck = false }: { stuck?: boolean }) => (
  <ReadyBox stuck={stuck} testId="ready">
    <button type="button" className="btn btn-primary btn-sm" data-testid="button">
      Create project
    </button>
    <span data-testid="line">The project is ready to be created.</span>
  </ReadyBox>
);

/** A pixel's border as the page draws one at its zoom. */
function hairline(): string {
  const probe = document.createElement('span');
  probe.style.border = '1px solid';
  document.body.append(probe);
  const { borderTopWidth } = getComputedStyle(probe);
  probe.remove();
  return borderTopWidth;
}

const middle = ({ left, width }: DOMRect) => left + width / 2;

describe('The ready box', () => {
  for (const [where, viewport, above] of [
    ['its button left of its line', { width: 1280, height: 720 }, false],
    ['at 743 px wide, where the page is the phone’s, its button above its line', { width: 743, height: 844 }, true],
  ] as const) {
    test(`stands at its chat’s end, a box with a border, as wide as what it holds and centred, its line muted, at the small size, ${where}`, async () => {
      await page.viewport(viewport.width, viewport.height);
      const screen = await mount(
        <Transcript home="feed" width="100%">
          <p>What shall we build?</p>
          <Box />
        </Transcript>,
      );
      const ready = screen.getByTestId('ready');
      const { borderTopStyle, borderTopWidth } = getComputedStyle(ready.element());
      expect({ borderTopStyle, borderTopWidth }).toEqual({ borderTopStyle: 'solid', borderTopWidth: hairline() });
      const words = screen.getByTestId('line').element();
      expect(coloursOf(words).text).toEqual(computedColour('hsl(var(--muted-foreground))'));
      expect(parseFloat(getComputedStyle(words).fontSize)).toBe(scaleOf('--text-sm'));

      const [box, button, line, column] = ['ready', 'button', 'line', 'chat'].map((testId) => boxOf(screen.getByTestId(testId)));
      expect(Math.abs(middle(box!) - middle(column!))).toBeLessThan(1);
      // As wide as what it holds: its padding around the button and the line, and no more, at the page's zoom.
      const held = Math.max(button!.right, line!.right) - Math.min(button!.left, line!.left);
      const zoom = Number(document.documentElement.style.getPropertyValue('--zoom'));
      expect(box!.width).toBeLessThan(held + 40 * zoom);
      expect(box!.width).toBeLessThan(column!.width);
      if (above) {
        expect(button!.bottom).toBeLessThanOrEqual(line!.top);
      } else {
        expect(button!.right).toBeLessThanOrEqual(line!.left);
        expect(Math.abs(button!.top + button!.height / 2 - (line!.top + line!.height / 2))).toBeLessThan(2);
      }
    });
  }

  test('sticks to the timeline’s foot, lifted by a shadow over what scrolls under it, and stands at the timeline’s end once scrolled there; on a phone too, its button above its line', async () => {
    const screen = await mount(
      <div className="flex h-window flex-col">
        <div className="scroll-frame feed-frame">
          <div className="feed scroll-view" data-testid="feed">
            <div className="feed-inner">
              {Array.from({ length: 12 }, (_, index) => (
                <article key={index} className="item open" style={{ flex: 'none', height: 160 }} data-testid="item">
                  Notice {index + 1}
                </article>
              ))}
              <Box stuck />
            </div>
          </div>
        </div>
      </div>,
    );
    const [feed, ready, last] = [screen.getByTestId('feed'), screen.getByTestId('ready'), screen.getByTestId('item').last()];
    const toEnd = (locator: Locator) => locator.element().scrollTo({ top: locator.element().scrollHeight });
    const overFoot = () => boxOf(feed).bottom - boxOf(ready).bottom;
    const fromEnd = () => scrolled(feed).furthest - scrolled(feed).top;

    // At the timeline's end the box stands there, under the last item, over the column's padding.
    toEnd(feed);
    await expect.poll(fromEnd).toBeLessThan(2);
    expect(boxOf(ready).top).toBeGreaterThanOrEqual(boxOf(last).bottom);
    expect(Math.abs(overFoot() - 20)).toBeLessThan(1.5);
    expect(getComputedStyle(ready.element()).boxShadow).not.toBe('none');
    expect(coloursOf(ready.element()).background).toEqual(computedColour('hsl(var(--background))'));

    // Scrolled away from the end it stays at the foot, 12px up, over the items that scroll under it.
    feed.element().scrollTo({ top: 0 });
    await expect.poll(overFoot).toBeCloseTo(12, 0);
    await expect.element(screen.getByTestId('button')).toBeInViewport({ ratio: 1 });
    await expect.element(last).not.toBeInViewport();
    const { left, top, width, height } = boxOf(ready);
    expect(ready.element().contains(document.elementFromPoint(left + width / 2, top + height / 2))).toBe(true);

    // On a phone: the same box, its button above its line, 12px over the timeline's foot at its end and away from it.
    await page.viewport(PHONE.width, PHONE.height);
    feed.element().scrollTo({ top: 0 });
    await expect.poll(overFoot).toBeCloseTo(12 * PHONE_ZOOM, 0);
    expect(boxOf(screen.getByTestId('button')).bottom).toBeLessThanOrEqual(boxOf(screen.getByTestId('line')).top);
    toEnd(feed);
    await expect.poll(fromEnd).toBeLessThan(2);
    expect(boxOf(ready).top).toBeGreaterThanOrEqual(boxOf(last).bottom);
    expect(Math.abs(overFoot() - 12 * PHONE_ZOOM)).toBeLessThan(1.5);
  });
});
