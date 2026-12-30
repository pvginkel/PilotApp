/**
 * A project's tile (F1.1, F1.4, F175.7): its name one line, cut with an ellipsis, its status icon before
 * it and its marks after it, on the list's grid at every width; its status line under it, a step
 * smaller, at most two lines; at the name line's end the count badge, then the plan's donut, sized off
 * the name, in the side column, in the narrow width's drawer and on the phone's home alike. The status
 * line's words are src/lib/utils/status-labels.test.ts's; that a tile has its counts from the server is
 * tests/projects/project-list.spec.ts's.
 */

import type { ReactNode } from 'react';
import { describe, expect, test } from 'vitest';
import { page, type Locator } from 'vitest/browser';
import { HomeFrame } from '@/components/projects/phone-home';
import { DeskBody } from '@/components/shell/desk-frame';
import { WindowFrame } from '@/components/shell/window-frame';
import type { ProjectTab } from '@/hooks/use-projects';
import { boxOf } from 'pilot-ui/testing/boxes';
import { WholeHomeHead } from '@/testing/heads';
import { mount } from '@/testing/mount';
import { Column, projectTab, WholeProjectList } from '@/testing/project-list';

/** A phone's zoom until a step is picked, 107 %. */
const PHONE_ZOOM = 32 / 30;

/** One item waiting on the person. */
const ONE = { count: 1, urgent: false, folded: 0 };
/** Of four steps one done and one in progress. */
const STEPS = { done: 1, total: 4, in_progress: ['Pitch the tent'] };

const named = (name: string, over: Partial<ProjectTab>) => projectTab({ id: name, address: name.toLowerCase(), name, ...over });

/** The tile `at` places down, by its parts. */
function tileOf(within: Pick<Locator, 'getByTestId'>, at = 0) {
  const tile = within.getByTestId('projects.tab').nth(at);
  const part = (name: string) => tile.getByTestId(`projects.tab.${name}`);
  return { tile, name: part('name'), status: part('status'), step: part('step'), marks: part('marks'), badge: part('badge'), ring: part('ring') };
}

/** The projects' tiles in the side column, 300 px wide. */
const listed = (...projects: ProjectTab[]) =>
  mount(
    <Column width={300}>
      <WholeProjectList projects={projects} />
    </Column>,
  );

/** A computed style of an element's, in pixels. */
const px = (locator: Locator, property: 'fontSize' | 'lineHeight') => parseFloat(getComputedStyle(locator.element())[property]);

/** Whether the middle of `part` stands on the line of `name`. */
function onLine(part: Locator, name: Locator) {
  const [own, line] = [boxOf(part), boxOf(name)];
  const middle = own.y + own.height / 2;
  return middle > line.y && middle < line.bottom;
}

describe('A project’s tile', () => {
  test('has a status line of at most two lines, ellipsized, the badge not in it', async () => {
    const long = (id: string) => `Step ${id} ${Array.from({ length: 23 }, (_, index) => `word${index}`).join(' ')}`;
    const screen = await listed(
      named('Long', { badge: ONE, progress: { done: 0, total: 2, in_progress: [long('a'), long('b')] } }),
      named('Short', { progress: { done: 0, total: 1, in_progress: ['Step a'] } }),
    );
    const lines = (step: Locator) => {
      const element = step.element();
      return { lines: Math.round(element.clientHeight / px(step, 'lineHeight')), cut: element.scrollHeight > element.clientHeight };
    };
    const { tile, step, status, badge } = tileOf(screen);
    const words = `${long('a')} · ${long('b')}`;
    await expect.element(step).toHaveTextContent(words);
    await expect.element(step).toHaveAttribute('title', words);
    await expect.element(badge).toHaveTextContent('1');
    expect(lines(step)).toEqual({ lines: 2, cut: true });
    expect(getComputedStyle(step.element()).webkitLineClamp).toBe('2');
    // The badge stands on the name's line, inside the tab, and the status line has the width under it.
    expect(status.getByTestId('projects.tab.badge').query()).toBeNull();
    expect(boxOf(badge).right).toBeLessThanOrEqual(boxOf(tile).right);
    expect(boxOf(badge).bottom).toBeLessThanOrEqual(boxOf(step).y);
    // A short line is one line, and nothing is cut.
    expect(lines(tileOf(screen, 1).step)).toEqual({ lines: 1, cut: false });
  });

  test('stands on Chat’s list’s grid at every width: its icon centred 21.5 px in, its text 34 px in, the name one line however long, cut 8 px or more before the marks, the whole name its tooltip', async () => {
    const whole = 'A rather long project name that would wrap over its lines';
    const waits = { done: 0, total: 1, in_progress: [] };
    const screen = await listed(named('Short', { progress: waits }), named(whole, { badge: ONE, progress: waits }));
    const [short, long] = [tileOf(screen), tileOf(screen, 1)];
    await expect.element(long.badge).toHaveTextContent('1');

    /** The tab read at each width from its own down by `span`, a pixel at a time: what does not hold at any of them, and whether its name was cut at each. */
    const faults = ({ tile }: ReturnType<typeof tileOf>, span: number) => {
      const tab = tile.element() as HTMLElement;
      const part = (id: string) => tab.querySelector(`[data-testid="projects.tab.${id}"]`)!;
      const middle = (rect: DOMRect) => rect.top + rect.height / 2;
      const found: string[] = [];
      const cut = new Set<boolean>();
      const own = tab.getBoundingClientRect().width;
      for (let width = own; width >= own - span; width -= 1) {
        tab.style.width = `${width}px`;
        const box = tab.getBoundingClientRect();
        const title = part('name');
        const name = title.getBoundingClientRect();
        const icon = part('status-icon').getBoundingClientRect();
        const marks = part('marks').getBoundingClientRect();
        const centre = icon.left + icon.width / 2 - box.left;
        if (Math.abs(centre - 21.5) > 0.5) found.push(`${width}: the icon is centred ${centre}px in`);
        for (const [what, rect] of [['the icon', icon], ['the marks', marks]] as const) {
          const below = middle(rect) - middle(name);
          if (Math.abs(below - 1) > 0.5) found.push(`${width}: ${what} stand ${below}px below the name’s middle`);
        }
        if (Math.round(name.left - box.left) !== 34) found.push(`${width}: the name starts ${name.left - box.left}px in`);
        if (Math.abs(name.height - parseFloat(getComputedStyle(title).lineHeight)) > 0.5) found.push(`${width}: the name is ${name.height}px high`);
        const step = Math.round(part('step').getBoundingClientRect().left - box.left);
        if (step !== 34) found.push(`${width}: the status line starts ${step}px in`);
        if (icon.bottom > part('status').getBoundingClientRect().top + 2) found.push(`${width}: the icon reaches into the status line`);
        if (Math.round(box.right - marks.right) !== 16) found.push(`${width}: the marks end ${box.right - marks.right}px before the tab’s edge`);
        if (marks.left - name.right < 7.5) found.push(`${width}: the name ends ${marks.left - name.right}px before the marks`);
        cut.add(title.scrollHeight > title.clientHeight);
      }
      tab.style.width = '';
      return { found, cut: [...cut] };
    };

    expect(faults(short, 0)).toEqual({ found: [], cut: [false] });
    // Down to the narrowest the list stands, 240px, the name cut at every width.
    expect(faults(long, 60)).toEqual({ found: [], cut: [true] });
    expect(getComputedStyle(long.name.element()).webkitLineClamp).toBe('1');
    await expect.element(long.name).toHaveAttribute('title', whole);
    await expect.element(short.name).toHaveAttribute('title', 'Short');
  });

  test('has at the name line’s end the badge, then the plan’s donut, sized off the name, the donut in its place with no badge; none on a draft or on a plan with no steps; the status line a step smaller', async () => {
    const screen = await listed(
      named('Waiting', { badge: ONE, progress: STEPS }),
      named('Quiet', { progress: STEPS }),
      named('Bare', {}),
      named('Draft', { state: 'draft', status: null, progress: STEPS }),
    );
    const [waiting, quiet, bare, draft] = [0, 1, 2, 3].map((at) => tileOf(screen, at));

    // The donut: the steps done, in progress and the rest, from twelve o'clock.
    expect(waiting.ring.css('circle').elements().map((circle) => circle.getAttribute('class'))).toEqual(['done', 'now', 'rest']);
    await expect.element(waiting.ring).toHaveAttribute('aria-hidden', 'true');

    // The badge first, then the donut, 4 px apart, on the name's line at its end.
    const name = px(waiting.name, 'fontSize');
    expect(name).toBe(16);
    const [badge, ring, box] = [waiting.badge, waiting.ring, waiting.tile].map(boxOf);
    expect(ring.x - badge.right).toBeCloseTo(4, 0);
    expect(box.right - ring.right).toBeCloseTo(16, 0);
    expect([waiting.badge, waiting.ring].map((mark) => onLine(mark, waiting.name))).toEqual([true, true]);
    // Sized off the name: the donut 1.2 times it square, the badge as high and at least as wide, its digit 0.75 times it.
    expect(ring.width).toBeCloseTo(name * 1.2, 1);
    expect(ring.height).toBeCloseTo(name * 1.2, 1);
    expect(badge.height).toBeCloseTo(name * 1.2, 1);
    expect(badge.width).toBeGreaterThanOrEqual(ring.width - 0.1);
    expect(px(waiting.badge, 'fontSize')).toBeCloseTo(name * 0.75, 1);

    // With no badge the donut keeps its place.
    expect(quiet.badge.query()).toBeNull();
    expect(boxOf(quiet.ring).x - boxOf(quiet.tile).x).toBeCloseTo(ring.x - box.x, 1);

    // None on a plan with no steps, nor on a draft.
    for (const none of [bare, draft]) {
      await expect.element(none.tile).toBeVisible();
      expect(none.ring.query()).toBeNull();
      expect(none.marks.query()).toBeNull();
    }

    // The status line a step smaller than the name, the type scale's --text-sm.
    const smaller = parseFloat(getComputedStyle(waiting.tile.element()).getPropertyValue('--text-sm'));
    expect(px(waiting.status, 'fontSize')).toBe(smaller);
    expect(smaller).toBeLessThan(name);
  });
});

const nothing = () => undefined;

for (const { where, size, zoom, frame } of [
  {
    where: 'in the narrow width’s drawer',
    size: [1100, 800],
    zoom: 1,
    frame: (list: ReactNode) => (
      <div className="screen-stack">
        <DeskBody away={false} drawer={{ open: true, toggle: nothing, close: nothing }} list={list}>
          <p>The timeline</p>
        </DeskBody>
      </div>
    ),
  },
  {
    where: 'on the phone’s home, at its step',
    size: [390, 844],
    zoom: PHONE_ZOOM,
    frame: (list: ReactNode) => (
      <HomeFrame head={<WholeHomeHead />} tabs={null}>
        {list}
      </HomeFrame>
    ),
  },
] as const) {
  test(`A project’s tile has its badge and its donut ${where}`, async () => {
    await page.viewport(size[0], size[1]);
    const screen = await mount(<WindowFrame>{frame(<WholeProjectList projects={[named('Waiting', { badge: ONE, progress: STEPS })]} />)}</WindowFrame>);
    const { name, badge, ring } = tileOf(screen);
    await expect.element(badge).toBeVisible();
    await expect.element(badge).toHaveTextContent('1');
    expect([badge, ring].map((mark) => onLine(mark, name))).toEqual([true, true]);
    expect(boxOf(ring).x - boxOf(badge).right).toBeCloseTo(4 * zoom, 0);
    expect(boxOf(ring).height).toBeCloseTo(16 * 1.2 * zoom, 1);
    expect(boxOf(badge).height).toBeCloseTo(boxOf(ring).height, 1);
  });
}
