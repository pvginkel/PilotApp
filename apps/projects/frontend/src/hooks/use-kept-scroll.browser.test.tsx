/**
 * The main area set back to where its view was left (use-kept-scroll.ts), and what moves it there: a line
 * that comes over the rows while the quick filters' counts are still to come, the person's own scroll, and
 * the browser's anchoring, which use-selected-row.ts turns off as well; and where it and its rows stand once
 * a page that is hidden is shown again. The view stands in the dashboard's own boxes, its rows and what is
 * over them of a height the test gives. That each place comes back where the person left it, over the
 * server's answers and a reload, is Playwright's (tests/dashboard/tabs.spec.ts, call-selected.spec.ts,
 * items.spec.ts, reader-folds.spec.ts).
 */

import { useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { describe, expect, test } from 'vitest';
import type { Locator } from 'vitest/browser';
import { useKeptScroll } from '@/hooks/use-kept-scroll';
import { useSelectedRow } from '@/hooks/use-selected-row';
import { boxOf } from 'pilot-ui/testing/boxes';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { Dash } from '@/testing/dash';
import { mount } from '@/testing/mount';
import { own } from '@/testing/own';

/** What the main area shows: a view in one place, the lines over its rows, whether one can still come, and whether the rows are held. */
interface Shown {
  place: string;
  lines: number;
  filling: boolean;
  holds: boolean;
}

const RIDES: Shown = { place: 'rides', lines: 2, filling: false, holds: false };
const LINE = 34;

/** A view in its boxes; a press takes it through the `steps`, one after another, before the browser draws. */
function View({ tab, steps }: { tab: string; steps: Partial<Shown>[] }) {
  const [shown, setShown] = useState(RIDES);
  const { scrollRef } = useKeptScroll(tab, 'main', shown.place);
  const chart = useRef<HTMLDivElement>(null);
  useSelectedRow(chart, null, false, shown.holds);
  return (
    <>
      <button type="button" onClick={() => steps.forEach((step) => flushSync(() => setShown((now) => ({ ...now, ...step }))))}>
        Go on
      </button>
      <Dash mainRef={scrollRef} filling={shown.filling} scope={shown.lines > 0 && <div style={{ height: shown.lines * LINE }} />}>
        <div ref={chart}>
          {Array.from({ length: 40 }, (_, index) => (
            <div key={index} style={{ height: LINE }}>
              {`Ride ${index + 1}`}
            </div>
          ))}
        </div>
      </Dash>
    </>
  );
}

/** Two frames: the scroll's event and the observer of the box's sizes come with them. */
const frames = () => new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn)));

/** The view drawn, by its parts: `ready` answers with what takes it through more steps at once, and `go` takes it through them, and has them drawn. */
async function viewOf() {
  const tab = own('tab');
  const screen = await mount(<View tab={tab} steps={[]} />);
  const main = screen.getByTestId('dashboard.main');
  const ready = async (...steps: Partial<Shown>[]) => {
    await screen.rerender(<View tab={tab} steps={steps} />);
    const button = screen.getByRole('button', { name: 'Go on', includeHidden: true }).element() as HTMLElement;
    return () => button.click();
  };
  const go = async (...steps: Partial<Shown>[]) => {
    (await ready(...steps))();
    await frames();
  };
  const scrollTo = async (top: number) => {
    main.element().scrollTop = top;
    await frames();
  };
  return { main, ready, go, scrollTo, ride: screen.getByText('Ride 9', { exact: true }) };
}

const topOf = (main: Locator) => main.element().scrollTop;

/** The view left at 100 for another, which starts at its top. */
async function leftAt100() {
  const view = await viewOf();
  await view.scrollTo(100);
  const stood = boxOf(view.ride).top;
  await view.go({ place: 'walks' });
  expect(topOf(view.main)).toBe(0);
  return { ...view, stood };
}

test('stands where it was left as the line of the counts comes before the browser has told of its being set back', async () => {
  const { main, go, ride, stood } = await leftAt100();
  await go({ place: 'rides', lines: 1, filling: true }, { lines: 2, filling: false });
  expect(topOf(main)).toBe(100);
  expect(boxOf(ride).top).toBe(stood);
});

test('is left to the person once they scroll it while the counts are to come: the rows they look at stand still as the line comes over them', async () => {
  const { main, go, scrollTo, ride } = await leftAt100();
  await go({ place: 'rides', lines: 1, filling: true });
  await scrollTo(60);
  const looked = boxOf(ride).top;
  await go({ lines: 2, filling: false });
  expect(boxOf(ride).top).toBe(looked);
  expect(topOf(main)).toBe(60 + LINE);
});

test('once set back, a line that comes over the rows leaves them where they stand', async () => {
  const { main, go, ride, stood } = await leftAt100();
  await go({ place: 'rides', lines: 1, filling: true });
  await go({ lines: 2, filling: false });
  expect(boxOf(ride).top).toBe(stood);
  await go({ lines: 3 });
  expect(boxOf(ride).top).toBe(stood);
  expect(topOf(main)).toBe(100 + LINE);
});

test('has the browser’s anchoring off while it is set back and while its rows are held, whichever ends first, and on else', async () => {
  const { main, go } = await leftAt100();
  const anchoring = () => getComputedStyle(main.element()).overflowAnchor;
  expect(anchoring()).toBe('auto');
  await go({ place: 'rides', lines: 1, filling: true, holds: true });
  expect(anchoring()).toBe('none');
  await go({ holds: false });
  expect(anchoring()).toBe('none');
  await go({ holds: true });
  await go({ lines: 2, filling: false });
  expect(anchoring()).toBe('none');
  await go({ holds: false });
  expect(anchoring()).toBe('auto');
});

test('is set back no more once what stood over its rows goes from the page, nothing else to come', async () => {
  const { main, go } = await leftAt100();
  await go({ place: 'rides', lines: 1, filling: true });
  await go({ lines: 0, filling: false });
  expect(getComputedStyle(main.element()).overflowAnchor).toBe('auto');
});

test('has its rows held as what stood over them goes from the page', async () => {
  const { main, go, scrollTo, ride } = await viewOf();
  await go({ holds: true });
  await scrollTo(100);
  const stood = boxOf(ride).top;
  await go({ lines: 0 });
  expect(boxOf(ride).top).toBe(stood);
  expect(topOf(main)).toBe(100 - 2 * LINE);
});

describe('In a page hidden and shown again', () => {
  test('stands where the person left it, and is kept there, a scroll whose event came after the hiding too', async () => {
    const { main, go, scrollTo } = await viewOf();
    await scrollTo(100);
    main.element().scrollTop = 130;
    await hidePage();
    await showPage();
    expect(topOf(main)).toBe(130);

    await go({ place: 'walks' });
    await go({ place: 'rides' });
    expect(topOf(main)).toBe(130);
  });

  test('shows another place that came meanwhile at its top, and the one before where the person left it', async () => {
    const { main, go, scrollTo } = await viewOf();
    await scrollTo(100);
    main.element().scrollTop = 130;
    await hidePage();
    await go({ place: 'walks', filling: true });
    await showPage();
    expect(topOf(main)).toBe(0);
    // It stands there, and is not being set back, though it is being filled.
    expect(getComputedStyle(main.element()).overflowAnchor).toBe('auto');

    // The scroll had no size to be read at before the place was gone.
    await go({ place: 'rides' });
    expect(topOf(main)).toBe(100);
  });

  test('shows another place at its top where the event of the last scroll of the one before comes to it', async () => {
    const { main, ready, scrollTo } = await viewOf();
    await scrollTo(100);
    const another = await ready({ place: 'walks' });
    main.element().scrollTop = 130;
    const hidden = hidePage();
    another();
    await hidden;
    await showPage();
    expect(topOf(main)).toBe(0);
  });

  test('is set back once shown, and again as the line of the counts comes', async () => {
    const { main, go, ride, stood } = await leftAt100();
    await hidePage();
    await go({ place: 'rides', lines: 1, filling: true });
    await showPage();
    expect(topOf(main)).toBe(100);
    await go({ lines: 2, filling: false });
    expect(topOf(main)).toBe(100);
    expect(boxOf(ride).top).toBe(stood);
  });

  test('being set back, is left to the person who scrolled it as it was hidden', async () => {
    const { main, go } = await leftAt100();
    await go({ place: 'rides', lines: 1, filling: true });
    main.element().scrollTop = 60;
    await hidePage();
    await showPage();
    await go({ lines: 2, filling: false });
    expect(topOf(main)).toBe(60 + LINE);
  });

  test('has the rows held where they stood, a line come over them meanwhile', async () => {
    const { main, go, scrollTo, ride } = await viewOf();
    await go({ holds: true });
    await scrollTo(100);
    const stood = boxOf(ride).top;
    await hidePage();
    await go({ lines: 3 });
    await showPage();
    expect(boxOf(ride).top).toBe(stood);
    expect(topOf(main)).toBe(100 + LINE);
  });

  test('has the rows held at their top where they were drawn meanwhile', async () => {
    await hidePage();
    const { main, go } = await viewOf();
    await go({ holds: true });
    await showPage();
    expect(topOf(main)).toBe(0);
    await go({ lines: 3 });
    expect(topOf(main)).toBe(LINE);
  });
});
