/**
 * The frame off a phone (F98.1): the side column beside the centre, from the page's top; at the narrow width
 * (F98.2) the side column a drawer over the centre, opened from the button at the start of a project's head
 * (D420), which it slides over, behind its scrim, with no rule at its edge, the page behind it darkening as far as
 * it has come in, 30% black in the light theme and 80% in the dark; under reduced motion it comes and goes at once.
 * The head leaves the button its room, in one row and in two, and on a screen with no head the button stands alone
 * in the same place. Which widths are the narrow one is src/hooks/use-narrow.browser.test.tsx's; that the app draws
 * the frame by them, and that switching projects closes the drawer, tests/shell/layout.spec.ts's.
 */

import { useState, type ReactNode } from 'react';
import { describe, expect, test } from 'vitest';
import { commands, page, type Locator } from 'vitest/browser';
import { DeskBody } from '@/components/shell/desk-frame';
import { DrawerButton } from '@/components/shell/drawer';
import { WindowFrame } from '@/components/shell/window-frame';
import { usePageListWidth } from '@/hooks/use-list-width';
import { useNarrow } from '@/hooks/use-narrow';
import { boxOf } from 'pilot-ui/testing/boxes';
import { cssColour } from 'pilot-ui/testing/colours';
import { SaysInView } from '@/testing/in-view';
import { mount } from '@/testing/mount';
import { planTask } from '@/testing/plan';
import { projectHead } from '@/testing/project';
import { WholeProjectHead } from '@/testing/project-head';

/** How far out the closed drawer stands: its 300px and a twentieth, for its shadow. */
const OUT = -1.05 * 300;

/** A project's head on a page of this width, a step of its plan in progress. */
const project = (name: string, width: number) => <WholeProjectHead project={projectHead({ name, tasks: [planTask('a', 'in_progress')] })} width={width} />;

/** The frame, its list a word, the drawer open or closed as its own presses leave it. */
function Frame({ children }: { children: ReactNode }) {
  const narrow = useNarrow();
  const [open, setOpen] = useState(false);
  usePageListWidth();
  const drawer = narrow ? { open, toggle: () => setOpen(!open), close: () => setOpen(false) } : null;
  return (
    <WindowFrame>
      <div className="screen-stack">
        <DeskBody away={false} inView drawer={drawer} toggle={drawer && <DrawerButton drawer={drawer} tinted={false} />} list={<p>Camping</p>}>
          {children}
        </DeskBody>
      </div>
    </WindowFrame>
  );
}

/** The frame in a window of this size, by its parts, a project's head in it unless `centre` is given. */
async function frame(width: number, height: number, centre: ReactNode = project('Canoeing', width >= 1200 ? width - 300 : width)) {
  await page.viewport(width, height);
  const screen = await mount(<Frame>{centre}</Frame>);
  return {
    screen,
    toggle: screen.getByTestId('shell.drawer-toggle'),
    app: screen.getByTestId('shell.app'),
    side: screen.getByTestId('shell.side'),
    scrim: screen.getByTestId('shell.scrim'),
    centre: screen.getByTestId('shell.centre'),
    head: screen.getByTestId('project.head'),
    name: screen.getByTestId('project.name'),
  };
}

const styleOf = (locator: Locator) => getComputedStyle(locator.element());

/** What a press at the middle of `locator` lands on. */
function landsOn(locator: Locator): Element | null {
  const { x, y, width, height } = boxOf(locator);
  return document.elementFromPoint(x + width / 2, y + height / 2);
}

/**
 * Presses `button` and reads the drawer and its scrim as the frame changes, before the page paints:
 * where it moves, where it starts.
 */
function pressAndRead({ app, side, scrim }: Awaited<ReturnType<typeof frame>>, button: Locator) {
  return new Promise<{ x: number; darkening: string }>((resolve) => {
    const observer = new MutationObserver(() => {
      observer.disconnect();
      resolve({ x: boxOf(side).x, darkening: styleOf(scrim).opacity });
    });
    observer.observe(app.element(), { attributeFilter: ['data-drawer'] });
    (button.element() as HTMLElement).click();
  });
}

describe('The frame off a phone', () => {
  test('stands the side column beside the centre, from the page’s top, with no drawer and no button for one', async () => {
    const { toggle, side, scrim, centre, head, name } = await frame(1280, 720);
    await expect.element(side).toBeVisible();
    expect(toggle.query()).toBeNull();
    expect(scrim.query()).toBeNull();
    const [column, middle] = [side, centre].map(boxOf);
    // The lists' width until set (F175.7).
    expect(column).toMatchObject({ x: 0, y: 0, width: 300, height: 720 });
    expect(middle).toMatchObject({ x: 300, y: 0, width: 980 });
    expect(boxOf(name).x).toBe(boxOf(head).x + 24);
  });
});

describe('What lies in the Projects screen', () => {
  const screen = (away: boolean, inView: boolean) => (
    <DeskBody away={away} inView={inView} drawer={null} list={null}>
      <SaysInView />
    </DeskBody>
  );

  test('is out of view while the shell hides the page’s frame, the screen laid out there as it was', async () => {
    const drawn = await mount(screen(false, true));
    const [app, says] = [drawn.getByTestId('shell.app'), drawn.getByTestId('in-view')];
    await expect.element(says).toHaveTextContent('in view');
    await drawn.rerender(screen(false, false));
    await expect.element(says).toHaveTextContent('out of view');
    await expect.element(says).toBeVisible();
    await expect.element(app).not.toHaveAttribute('inert');
    await drawn.rerender(screen(true, false));
    await expect.element(app).toHaveAttribute('inert');
  });
});

describe('The frame at the narrow width', () => {
  test('stands the centre across the page, the drawer out of sight and its button at the start of a project’s head, before its name', async () => {
    const wide = await frame(1280, 720);
    const { height } = boxOf(wide.head);
    await wide.screen.unmount();
    const { screen, toggle, side, scrim, centre, head, name } = await frame(1100, 800);
    await expect.element(side).not.toBeVisible();
    await expect.element(scrim).not.toBeVisible();
    await expect.element(toggle).toBeVisible();
    await expect.element(toggle).toHaveAccessibleName('Projects');
    await expect.element(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(screen.container.querySelector('button, a[href], input, select, [tabindex]')).toBe(toggle.element());
    expect(landsOn(toggle)?.closest('button')).toBe(toggle.element());
    expect(boxOf(centre)).toMatchObject({ x: 0, y: 0, width: 1100 });
    const [own, whole, named] = [toggle, head, name].map(boxOf);
    expect(own).toMatchObject({ width: 36, height: 36 });
    // Its icon on the head's padding, its middle the name's, the head as high as on a wide window.
    expect(own.x + 8).toBe(24);
    expect(whole).toMatchObject({ x: 0, y: 0, width: 1100, height });
    expect(Math.abs(own.y + own.height / 2 - (named.y + named.height / 2))).toBeLessThanOrEqual(1.5);
    expect(named.x).toBe(own.right + 8);
  });

  test('has the button before the name’s row where a tight head stands in two, neither row under it', async () => {
    const { screen, toggle, head, name } = await frame(744, 800, project('Canoeing down the whole of the river and back again before the frost', 360));
    await expect.element(head).toHaveClass('two-rows');
    const [own, named] = [toggle, name].map(boxOf);
    expect(named.x).toBe(own.right + 8);
    expect(named.y).toBeLessThan(own.y + own.height / 2);
    expect(named.bottom).toBeGreaterThan(own.y + own.height / 2);
    expect(boxOf(screen.getByTestId('project.step')).x).toBeGreaterThanOrEqual(own.right);
  });

  test('has the button alone in the same place on a screen with no head', async () => {
    const withHead = await frame(1100, 800);
    const own = boxOf(withHead.toggle);
    await withHead.screen.unmount();
    const { toggle, head } = await frame(1100, 800, <p>No projects yet</p>);
    expect(head.query()).toBeNull();
    await expect.element(toggle).toBeVisible();
    expect(boxOf(toggle)).toEqual(own);
  });

  test('slides the drawer over the button as that is pressed, from the page’s top and behind its scrim, and a press on the scrim closes it', async () => {
    const { toggle, side, scrim } = await frame(1100, 800);
    await toggle.click();
    await expect.element(toggle).toHaveAttribute('aria-expanded', 'true');
    await expect.poll(() => boxOf(side).x).toBe(0);
    expect(boxOf(side)).toMatchObject({ y: 0, width: 300, height: 800 });
    await expect.element(side).toBeVisible();
    await expect.element(scrim).toBeVisible();
    expect(styleOf(scrim).opacity).toBe('1');
    expect(side.element().contains(landsOn(toggle))).toBe(true);

    // Beside the drawer, which covers the scrim's left 300px.
    await scrim.click({ position: { x: 350, y: 300 } });
    await expect.element(side).not.toBeVisible();
    await expect.element(scrim).not.toBeVisible();
    await expect.element(toggle).toHaveAttribute('aria-expanded', 'false');

    // The focus is still on the button, whose key opens the drawer and closes it too.
    for (const shown of [true, false]) {
      (toggle.element() as HTMLElement).click();
      if (shown) await expect.element(side).toBeVisible();
      else await expect.element(side).not.toBeVisible();
    }
  });

  test('ends at 1200 px, where the side column stands again, and starts at 744 px', async () => {
    const { toggle, side, scrim } = await frame(1100, 800);
    await expect.element(toggle).toBeVisible();
    await page.viewport(1200, 800);
    await expect.element(toggle).not.toBeInTheDocument();
    expect(scrim.query()).toBeNull();
    await expect.element(side).toBeVisible();
    expect(boxOf(side).width).toBe(300);
    await page.viewport(744, 800);
    await expect.element(toggle).toBeVisible();
    await expect.element(side).not.toBeVisible();
  });

  test('stands the drawer on the list’s tint with no rule at its edge, the page behind it darkening as far as it has come', async () => {
    const { app, toggle, side, scrim } = await frame(1100, 800);
    await toggle.click();
    await expect.element(side).toBeVisible();
    await expect.element(scrim).toBeVisible();
    expect(styleOf(scrim).opacity).toBe('1');
    expect(styleOf(side).borderRightWidth).toBe('0px');
    for (const [colorScheme, darkness] of [
      ['light', 'rgba(0, 0, 0, 0.3)'],
      ['dark', 'rgba(0, 0, 0, 0.8)'],
    ] as const) {
      await commands.emulateMedia({ colorScheme });
      await expect.element(document.documentElement).toHaveAttribute('data-theme', colorScheme);
      expect(styleOf(side).backgroundColor).toBe(cssColour('hsl(var(--side))'));
      expect(styleOf(scrim).backgroundColor).toBe(darkness);
    }

    // Halfway in, the page half as dark.
    const own = app.element() as HTMLElement;
    own.style.transition = 'none';
    own.style.setProperty('--drawer', '0.5');
    expect(boxOf(side).x).toBeCloseTo(0.5 * OUT, 1);
    expect(styleOf(scrim).opacity).toBe('0.5');
  });

  test('slides the drawer in and out as the page darkens and lightens, and under reduced motion opens and closes it at once', async () => {
    const drawn = await frame(1100, 800);
    const { toggle, side, scrim } = drawn;
    await commands.emulateMedia({ reducedMotion: 'no-preference' });

    // It starts where it was, and moves.
    const opening = await pressAndRead(drawn, toggle);
    expect(opening.x).toBeCloseTo(OUT, 0);
    expect(opening.darkening).toBe('0');
    await expect.poll(() => boxOf(side).x).toBe(0);
    await expect.poll(() => styleOf(scrim).opacity).toBe('1');
    expect(await pressAndRead(drawn, scrim)).toEqual({ x: 0, darkening: '1' });
    await expect.element(side).not.toBeVisible();
    await expect.element(scrim).not.toBeVisible();

    await commands.emulateMedia({ reducedMotion: 'reduce' });
    expect(await pressAndRead(drawn, toggle)).toEqual({ x: 0, darkening: '1' });
    await expect.element(side).toBeVisible();
    const closed = await pressAndRead(drawn, scrim);
    expect(closed.x).toBeCloseTo(OUT, 0);
    expect(closed.darkening).toBe('0');
    expect(styleOf(side).visibility).toBe('hidden');
  });
});
