/**
 * What a document's frame keeps of its scroll (F28.1, F98.4): off a phone each tab of a project's line
 * (use-doc-tabs.ts) stands where it was read while another shows, one closed and opened again at its
 * top, and one read to its end shows its end where its body reaches less far by then, and stays there
 * as its text grows; on a phone a view stands so once the view over it is taken off, also where that
 * came before the browser told of the last scroll or before the view's read was drawn; and both also in a
 * page that is hidden and shown again, there at what was being read, however high what stands above it is
 * by then. A tab that the page opens at has the focus, in a page that opens out of view as that is
 * first shown. The timeline under the tabs, and a tab whose read is gone from the page meanwhile, are
 * tests/projects/doc-tabs.spec.ts's.
 */

import { useState, type ReactNode } from 'react';
import { useLocation } from '@tanstack/react-router';
import { describe, expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { told } from 'pilot-core-frame';
import { Overlay } from '@/components/overlay/overlay';
import { DocTabContext, useDocTabs } from '@/hooks/use-doc-tabs';
import { PhoneViewContext } from '@/hooks/use-phone-tab';
import { ShownProjectContext } from '@/hooks/use-project-address';
import type { DocTab } from '@/lib/browser-state';
import { holdFirstFocus } from '@/lib/first-focus';
import { boxOf, scrolled } from 'pilot-ui/testing/boxes';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { mount } from '@/testing/mount';
import { AT_PROJECT } from '@/testing/on-timeline';
import { own } from '@/testing/own';

const tab = (id: string): DocTab => ({ key: `document ${id}`, kind: 'document', id, path: `documents/${id}` });
const LONG = tab('the-long-trip');
const OTHER = tab('the-other-trip');

const paragraphs = (count: number, of: string) =>
  Array.from({ length: count }, (_, index) => (
    <p key={index} className="mb-3">
      Paragraph {index + 1} of {of}.
    </p>
  ));

const Titled = ({ of, children }: { of: string; children: ReactNode }) => (
  <Overlay showing={of} titles={<h2 data-testid="title">{of}</h2>} foot={null} onClose={() => undefined}>
    {children}
  </Overlay>
);

/** A project's tab line, a button to show each tab and one to close it, over the tab the address shows, `count` paragraphs long. */
function Tabs({ count }: { count: number }) {
  const { pathname } = useLocation();
  const shown = [LONG, OTHER].find((each) => pathname === `${AT_PROJECT}/${each.path}`) ?? null;
  const line = useDocTabs(shown);
  return (
    <div className="flex h-window flex-col">
      <button type="button" onClick={() => line.show(null)}>
        Timeline
      </button>
      {[LONG, OTHER].map((each) => (
        <span key={each.key}>
          <button type="button" onClick={() => line.show(each)}>
            Show {each.id}
          </button>
          <button type="button" onClick={() => line.close(each.key)}>
            Close {each.id}
          </button>
        </span>
      ))}
      <div className="stage">
        {shown !== null && (
          <DocTabContext key={shown.key} value={line.shown(shown.key)}>
            <Titled of={shown.id!}>{paragraphs(count, shown.id!)}</Titled>
          </DocTabContext>
        )}
      </div>
    </div>
  );
}

const project = (id: string, count = 40) => (
  <ShownProjectContext value={{ id: own(id), address: 'camping', archived: false, autopilotOff: false }}>
    <Tabs count={count} />
  </ShownProjectContext>
);

/** Scrolled to `at`, a whole pixel of which the browser may round off. */
const stands = (top: number, at: number) => expect(Math.abs(top - at)).toBeLessThanOrEqual(1);

async function drawn(ui: ReactNode) {
  const screen = await mount(ui, { at: AT_PROJECT });
  const [body, title] = [screen.getByTestId('overlay.body'), screen.getByTestId('title')];
  return {
    screen,
    top: () => scrolled(body).top,
    end: () => scrolled(body).furthest,
    press: (name: string) => screen.getByRole('button', { name }).click(),
    titled: (words: string) => expect.element(title).toHaveTextContent(words),
    /** Reads the body to `at`, which the frame hears as it scrolls. */
    read: async (at: number) => {
      const heard = new Promise((done) => body.element().addEventListener('scroll', done, { once: true }));
      body.element().scrollTo({ top: at });
      await heard;
      stands(scrolled(body).top, at);
    },
  };
}

describe('A document’s tab', () => {
  test('keeps its scroll while another shows; one closed and opened again starts at its top', async () => {
    await page.viewport(1280, 520);
    const { top, press, titled, read } = await drawn(project('00000000-0000-4000-8000-0000000000d1'));
    await press('Show the-long-trip');
    await titled('the-long-trip');
    expect(top()).toBe(0);
    await read(300);
    await press('Show the-other-trip');
    await titled('the-other-trip');
    expect(top()).toBe(0);
    await read(120);

    await press('Show the-long-trip');
    await titled('the-long-trip');
    stands(top(), 300);
    await press('Show the-other-trip');
    await titled('the-other-trip');
    stands(top(), 120);

    await press('Close the-long-trip');
    await press('Show the-long-trip');
    await titled('the-long-trip');
    expect(top()).toBe(0);
  });

  test('read to its end, shown again where its body reaches less far, shows its end, and stays there as its text grows', async () => {
    await page.viewport(1280, 520);
    const id = '00000000-0000-4000-8000-0000000000d2';
    const { screen, top, end, press, titled, read } = await drawn(project(id));
    await press('Show the-long-trip');
    await titled('the-long-trip');
    const was = end();
    expect(was).toBeGreaterThan(0);
    await read(was);

    await press('Timeline');
    await page.viewport(1280, 720);
    await press('Show the-long-trip');
    await titled('the-long-trip');
    expect(end()).toBeLessThan(was);
    stands(top(), end());

    const shown = top();
    await screen.rerender(project(id, 60));
    await expect.element(screen.getByText('Paragraph 60 of the-long-trip.')).toBeInTheDocument();
    expect(end()).toBeGreaterThan(shown);
    expect(top()).toBe(shown);
  });

  test('takes the focus as the page opens at it, and in one that opens out of view as that is first shown', async () => {
    const at = { at: `${AT_PROJECT}/${LONG.path}` };
    const opened = await mount(project('00000000-0000-4000-8000-0000000000d7'), at);
    await expect.element(opened.getByTestId('overlay')).toHaveFocus();
    await opened.unmount();

    const { tell, ...shown } = told(false);
    holdFirstFocus(shown);
    const screen = await mount(project('00000000-0000-4000-8000-0000000000d8'), at);
    await expect.element(screen.getByTestId('title')).toBeVisible();
    await expect.element(document.body).toHaveFocus();
    tell(true);
    await expect.element(screen.getByTestId('overlay')).toHaveFocus();
  });

  test('opened again at a block in a page that is hidden goes there as that is shown, and not to where it was read', async () => {
    await hidePage();
    const screen = await mount(
      <div className="flex h-window flex-col">
        <div className="stage">
          <DocTabContext value={{ close: () => undefined, scroll: 900, keep: () => undefined }}>
            <Overlay showing="trip" at={{ item: 'trip', block: 'D1', press: 1 }} titles={<h2>The trip</h2>} foot={null} onClose={() => undefined}>
              {paragraphs(20, 'the trip')}
              <div data-block-id="D1">Which tent?</div>
              {paragraphs(40, 'the way back')}
            </Overlay>
          </DocTabContext>
        </div>
      </div>,
    );
    await showPage();
    const body = screen.getByTestId('overlay.body');
    expect(boxOf(screen.css('[data-block-id="D1"]')).top).toBeCloseTo(boxOf(body).top, 0);
    expect(scrolled(body).top).toBeGreaterThan(200);
  });

  test('keeps a scroll that the page was hidden right after: there as the page is shown, and as its tab is again', async () => {
    await page.viewport(1280, 520);
    const { screen, top, press, titled, read } = await drawn(project('00000000-0000-4000-8000-0000000000d3'));
    await press('Show the-long-trip');
    await titled('the-long-trip');
    await read(300);
    screen.getByTestId('overlay.body').element().scrollTop = 420;
    await hidePage();
    await showPage();
    stands(top(), 420);

    await press('Show the-other-trip');
    await titled('the-other-trip');
    await press('Show the-long-trip');
    await titled('the-long-trip');
    stands(top(), 420);
  });
});

describe('What is being read in a page hidden and shown again', () => {
  /** The trip in its frame, a tab or a phone's view, `above` of its paragraphs over the 40 that are read. */
  const trip = (above: number, view: boolean) => (
    <div className="flex h-window flex-col">
      <div className="stage">
        <PhoneViewContext value={view ? { back: () => undefined, under: null, scroll: 0, keep: () => undefined } : null}>
          <DocTabContext value={view ? null : { close: () => undefined, scroll: 0, keep: () => undefined }}>
            <Titled of="The trip">
              <div>{paragraphs(above, 'the way there')}</div>
              {paragraphs(40, 'the trip')}
            </Titled>
          </DocTabContext>
        </PhoneViewContext>
      </div>
    </div>
  );
  const frames = () => new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn)));

  async function reading(above: number, view: boolean) {
    const at = await drawn(trip(above, view));
    const line = at.screen.getByText('Paragraph 9 of the trip.');
    const body = at.screen.getByTestId('overlay.body');
    const under = () => boxOf(line).top - boxOf(body).top;
    await at.read(Math.round(under()) - 50);
    return { ...at, body, under, stood: under(), scrolled: at.top() };
  }

  const FRAMES = [
    { frame: 'a tab', view: false, window: [1280, 720] },
    { frame: 'a phone’s view', view: true, window: [390, 844] },
  ] as const;

  test.each(FRAMES)('stands where it stood in $frame, what is above it higher by then, and lower', async ({ view, window: [width, height] }) => {
    await page.viewport(width, height);
    const { screen, top, under, stood, scrolled } = await reading(1, view);
    await hidePage();
    await screen.rerender(trip(9, view));
    await showPage();
    stands(under(), stood);
    expect(top() - scrolled).toBeGreaterThan(100);

    await frames();
    await hidePage();
    await screen.rerender(trip(1, view));
    await showPage();
    stands(under(), stood);
    stands(top(), scrolled);
  });

  test('stands where it stood as near to the end as what went above it is high', async () => {
    const { screen, top, end } = await drawn(trip(9, false));
    const [body, line] = [screen.getByTestId('overlay.body'), screen.getByText('Paragraph 40 of the trip.')];
    const under = () => boxOf(line).top - boxOf(body).top;
    // Read there over a hiding, which nothing came in and whose showing scrolls nothing.
    body.element().scrollTop = end() - 60;
    await hidePage();
    await showPage();
    const stood = under();
    await hidePage();
    await screen.rerender(trip(1, false));
    await showPage();
    stands(under(), stood);
    stands(end() - top(), 60);
  });

  test('stands where it stood where the reader scrolled right before, and at its very top where it stood there', async () => {
    const { screen, body, top, under, stood, read } = await reading(0, false);
    body.element().scrollTop += 30;
    await hidePage();
    await screen.rerender(trip(9, false));
    await showPage();
    stands(under(), stood - 30);

    await hidePage();
    await screen.rerender(trip(0, false));
    await showPage();

    await read(0);
    await hidePage();
    await screen.rerender(trip(12, false));
    await showPage();
    await frames();
    expect(top()).toBe(0);
  });
});

describe('A phone’s view', () => {
  /** The handbook's view, `count` paragraphs long, none while its read is to come, a link at its end, and over it the attachment's it opens, whose arrow back takes it off, and which the browser's Forward shows again; `scrolls` where each was left. */
  function Views({ count, scrolls }: { count: number; scrolls: Map<string, number> }) {
    const [over, setOver] = useState(false);
    const shown = over ? 'Camp map' : 'How we travel';
    return (
      <div className="flex h-window flex-col">
        <button type="button" onClick={() => setOver(true)}>
          Forward
        </button>
        <div className="project">
          <PhoneViewContext
            key={shown}
            value={{ back: () => setOver(false), under: null, scroll: scrolls.get(shown) ?? 0, keep: (to) => void scrolls.set(shown, to) }}
          >
            <Overlay showing={shown} titles={<h2 data-testid="title">{shown}</h2>} foot={null} onClose={() => setOver(false)}>
              {over ? (
                <p>The camp is by the lake.</p>
              ) : (
                count > 0 && (
                  <>
                    {paragraphs(count, 'the handbook')}
                    <button type="button" onClick={() => setOver(true)}>
                      The map
                    </button>
                  </>
                )
              )}
            </Overlay>
          </PhoneViewContext>
        </div>
      </div>
    );
  }

  /** The browser's Forward, which scrolls nothing, as a pointer's press on the link would first, and which the view lies over. */
  const forward = (screen: Awaited<ReturnType<typeof mount>>) => (screen.getByRole('button', { name: 'Forward' }).element() as HTMLElement).click();

  test('shows its end, the view over it taken off, where it reads shorter by then than where it was read', async () => {
    await page.viewport(390, 844);
    const scrolls = new Map<string, number>();
    const { screen, top, end, press, titled, read } = await drawn(<Views count={60} scrolls={scrolls} />);
    await titled('How we travel');
    const was = end();
    await read(was);

    await press('The map');
    await titled('Camp map');
    expect(top()).toBe(0);
    await screen.rerender(<Views count={30} scrolls={scrolls} />);
    await press('Back');
    await titled('How we travel');
    await expect.element(screen.getByText('Paragraph 31 of the handbook.')).not.toBeInTheDocument();
    expect(end()).toBeGreaterThan(0);
    expect(end()).toBeLessThan(was);
    stands(top(), end());
  });

  test('left before the browser has told of its scroll stands where it was read as the view over it is taken off', async () => {
    await page.viewport(390, 844);
    const { screen, top, press, titled } = await drawn(<Views count={60} scrolls={new Map()} />);
    await titled('How we travel');
    screen.getByTestId('overlay.body').element().scrollTop = 500;
    forward(screen);
    await titled('Camp map');
    expect(top()).toBe(0);
    await press('Back');
    await titled('How we travel');
    stands(top(), 500);
  });

  test('left again before its read is drawn is still found where it was read', async () => {
    await page.viewport(390, 844);
    const scrolls = new Map<string, number>();
    const { screen, top, press, titled, read } = await drawn(<Views count={60} scrolls={scrolls} />);
    await titled('How we travel');
    await read(500);
    forward(screen);
    await titled('Camp map');
    await screen.rerender(<Views count={0} scrolls={scrolls} />);
    await press('Back');
    await titled('How we travel');
    expect(top()).toBe(0);
    forward(screen);
    await titled('Camp map');
    await screen.rerender(<Views count={60} scrolls={scrolls} />);
    await press('Back');
    await titled('How we travel');
    stands(top(), 500);
  });

  test('that comes, or whose read does, while the page is hidden stands where it was read as that is shown', async () => {
    await page.viewport(390, 844);
    const scrolls = new Map([['How we travel', 500]]);
    await hidePage();
    const whole = await drawn(<Views count={60} scrolls={scrolls} />);
    await showPage();
    stands(whole.top(), 500);
    await whole.screen.unmount();

    const { screen, top } = await drawn(<Views count={0} scrolls={scrolls} />);
    await hidePage();
    await screen.rerender(<Views count={60} scrolls={scrolls} />);
    stands(scrolls.get('How we travel')!, 500);
    await showPage();
    stands(top(), 500);
    // Set back once: it scrolls on from there.
    screen.getByTestId('overlay.body').element().scrollTop = 200;
    await hidePage();
    await showPage();
    stands(top(), 200);
    stands(scrolls.get('How we travel')!, 200);
  });
});
