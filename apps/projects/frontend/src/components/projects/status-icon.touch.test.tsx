/**
 * A tab's status icon under a finger (F1.3, F141.2), on a row of the phone's home and in the side
 * column of a touch screen: a tap asks to pause or to resume, a tap outside the question only
 * dismisses it, and either leaves the home where it is; a tap acts only where its own point lies
 * inside the icon, one beside it that Chromium hands the icon opening the project; and the hover a
 * phone keeps on what it tapped shows the status, not the next action's glyph. With a mouse and by its
 * keys it is status-icon.browser.test.tsx's.
 */

import { useLocation, useRouter } from '@tanstack/react-router';
import { describe, expect, onTestFinished, test, vi } from 'vitest';
import { page, userEvent, type Locator } from 'vitest/browser';
import { HomeFrame } from '@/components/projects/phone-home';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { Column, projectTab, WholeProjectList } from '@/testing/project-list';
import { tap } from 'pilot-ui/testing/touch';

type OnTurn = Parameters<typeof WholeProjectList>[0]['onTurn'];

const HOME = '/';
/** Another project's address, which the side column's page stands at. */
const ON_SCREEN = '/projects/on-screen';

/** The address the page stands at, and Back. */
function Place() {
  const { pathname } = useLocation();
  const { history } = useRouter();
  return (
    <>
      <output data-testid="address">{pathname}</output>
      <button type="button" onClick={() => history.back()} data-testid="back" />
    </>
  );
}

const List = ({ status, onTurn }: { status: 'idle' | 'paused'; onTurn: OnTurn }) => <WholeProjectList projects={[projectTab({ status })]} onTurn={onTurn} />;

const PLACES = {
  /** The project's row in the phone's home. */
  home: (list: React.ReactNode) => (
    <div className="flex h-window flex-col">
      <HomeFrame head={null} tabs={null}>
        {list}
      </HomeFrame>
      <Place />
    </div>
  ),
  /** Its tab in the side column. */
  column: (list: React.ReactNode) => (
    <>
      <Column width={300}>{list}</Column>
      <Place />
    </>
  ),
};

async function listedIn(where: keyof typeof PLACES, onTurn: OnTurn = undefined) {
  if (where === 'home') await page.viewport(390, 844);
  const drawn = (status: 'idle' | 'paused') => PLACES[where](<List status={status} onTurn={onTurn} />);
  const screen = await mount(drawn('idle'), { at: where === 'home' ? HOME : ON_SCREEN });
  return {
    read: (status: 'idle' | 'paused') => screen.rerender(drawn(status)),
    icon: screen.getByTestId('projects.tab.status-icon'),
    rest: screen.getByTestId('projects.tab.status-icon.rest'),
    hover: screen.getByTestId('projects.tab.status-icon.hover'),
    name: screen.getByTestId('projects.tab.name'),
    address: screen.getByTestId('address'),
    /** Back, as the browser's: a script's press, which leaves no pointer anywhere. */
    back: () => (screen.getByTestId('back').element() as HTMLElement).click(),
    ask: {
      root: page.getByTestId('projects.tab.pause-ask'),
      yes: page.getByTestId('projects.tab.pause-ask.yes'),
      cancel: page.getByTestId('projects.tab.pause-ask.cancel'),
    },
  };
}

const middleOf = (locator: Locator) => {
  const { left, top, width, height } = boxOf(locator);
  return { x: left + width / 2, y: top + height / 2 };
};

/** The points `by` pixels off the icon's box on each side, at its middle; a `by` below zero is inside it. */
function besideIcon(icon: Locator, by: number) {
  const { left, right, top, bottom } = boxOf(icon);
  const { x, y } = middleOf(icon);
  return { right: { x: right + by, y }, left: { x: left - by, y }, above: { x, y: top - by }, below: { x, y: bottom + by } };
}

/** Hears the page's clicks to the test's end: whether the browser gave each to a status icon. */
function clicksOnIcon(): boolean[] {
  const heard: boolean[] = [];
  const onClick = (event: MouseEvent) => heard.push((event.target as Element).closest('[data-testid="projects.tab.status-icon"]') !== null);
  window.addEventListener('click', onClick, { capture: true });
  onTestFinished(() => window.removeEventListener('click', onClick, { capture: true }));
  return heard;
}

describe('A tab’s status icon on the phone', () => {
  test('a tap on a row of the home asks to pause, its act pausing, and a tap asks to resume, its act resuming, the home staying where it is', async () => {
    const turn = vi.fn(() => Promise.resolve());
    const { read, icon, address, ask } = await listedIn('home', turn);

    await tap(middleOf(icon));
    await expect.element(ask.yes).toHaveTextContent('Pause');
    await expect.element(ask.root).toBeInViewport({ ratio: 1 });
    await tap(middleOf(ask.yes));
    expect(turn.mock.calls).toEqual([['camping', 'paused']]);
    await expect.element(ask.root).not.toBeInTheDocument();
    await expect.element(address).toHaveTextContent(HOME);

    await read('paused');
    await tap(middleOf(icon));
    await expect.element(ask.yes).toHaveTextContent('Resume');
    await tap(middleOf(ask.yes));
    expect(turn.mock.calls.slice(1)).toEqual([['camping', 'resumed']]);
    await expect.element(address).toHaveTextContent(HOME);
  });

  test('a tap outside the question only dismisses it: the row under it opens nothing, nothing is paused, the home staying where it is', async () => {
    const turn = vi.fn(() => Promise.resolve());
    const { icon, name, address, ask } = await listedIn('home', turn);

    await tap(middleOf(icon));
    await expect.element(ask.cancel).toHaveFocus();
    const heard = vi.fn();
    document.addEventListener('click', heard);
    onTestFinished(() => document.removeEventListener('click', heard));
    // The row's name, its link to the project, under the layer.
    await tap({ x: boxOf(name).left + 4, y: middleOf(name).y });
    await expect.element(ask.root).not.toBeInTheDocument();
    await expect.element(icon).toHaveFocus();
    expect(heard).not.toHaveBeenCalled();
    await expect.element(address).toHaveTextContent(HOME);
    expect(turn).not.toHaveBeenCalled();
  });

  test('a tap a few pixels beside the icon, which the browser hands the icon, opens the project and asks nothing; one at its edge inside it asks', async () => {
    const { icon, address, back, ask } = await listedIn('home');
    const onIcon = clicksOnIcon();

    for (const side of ['right', 'left', 'above', 'below'] as const) {
      await tap(besideIcon(icon, 3)[side]);
      await expect.element(address, { message: side }).toHaveTextContent('/projects/camping');
      expect(onIcon.at(-1), side).toBe(true);
      expect(ask.root.query()).toBeNull();
      back();
      await expect.element(address).toHaveTextContent(HOME);
    }

    await tap(besideIcon(icon, -2).right);
    await expect.element(ask.yes).toHaveTextContent('Pause');
    await expect.element(address).toHaveTextContent(HOME);
  });

  test('shows the status, not the next action’s glyph, under the hover a phone keeps after a tap', async () => {
    const { icon, rest, hover } = await listedIn('home');
    // A phone cannot hover, and keeps :hover on what it tapped until the next tap elsewhere.
    expect(matchMedia('(hover: hover)').matches).toBe(false);
    await icon.hover();
    expect(icon.element().matches(':hover')).toBe(true);
    await expect.element(rest).toBeVisible();
    await expect.element(hover).not.toBeVisible();
  });
});

describe('A tab’s status icon in the side column on a touch screen', () => {
  test('a tap at the icon asks; one a few pixels beside it opens the project; after it a click no pointer made, as a screen reader’s, asks, and so do a key and the mouse at the icon’s edge', async () => {
    const { icon, address, ask } = await listedIn('column');
    const onIcon = clicksOnIcon();

    await tap(middleOf(icon));
    await expect.element(ask.yes).toHaveTextContent('Pause');
    await expect.element(address).toHaveTextContent(ON_SCREEN);
    await tap(middleOf(ask.cancel));
    await expect.element(ask.root).not.toBeInTheDocument();

    await tap(besideIcon(icon, 3).right);
    await expect.element(address).toHaveTextContent('/projects/camping');
    expect(onIcon.at(-1)).toBe(true);
    expect(ask.root.query()).toBeNull();

    const element = icon.element() as HTMLElement;
    for (const press of [
      () => element.click(),
      async () => {
        element.focus();
        await userEvent.keyboard('{Enter}');
      },
      () => icon.click({ position: { x: boxOf(icon).width - 1, y: boxOf(icon).height / 2 } }),
    ]) {
      await press();
      await expect.element(ask.yes).toHaveTextContent('Pause');
      await userEvent.keyboard('{Escape}');
      await expect.element(ask.root).not.toBeInTheDocument();
    }
  });
});
