/**
 * The frame every screen sits in. A phone is a window under 744 px, or a screen under 600 px
 * either way (F98.3): on its side it stays one, never at the narrow width, and a desktop window
 * takes its frame only below 744 px, however short. Off a phone the top bar over the side column,
 * which stands beside the centre; at the narrow width, from 744 px and below 1200 px on a screen
 * that is no phone's (F98.2, F111), the side column is a drawer, opened from the top bar's toggle,
 * its first part, and lying under the top bar over the centre, behind its scrim, with no head of
 * its own; switching projects closes it. It
 * stands on the project list's tint with no rule at its edge, and the page behind it darkens as it
 * slides in, 30% black in the light theme and 80% in the dark, the scrim's opacity the share of its
 * way the drawer has come; under reduced motion it comes and goes at once. On a phone (F98.3, F111)
 * no top bar and no drawer: a project's head is the page's top, the arrow to the home its first
 * part, and a screen with no head has the arrow alone where a head's stands; the home's head is
 * the top bar's block of colour, a project head's height, its avatar opening the profile menu
 * (F98.6). The browser's own bar takes the bottom tabs' tint on a phone, one colour with a
 * project's head and its tabs, by the theme-colors the page is served with, and the top bar's off
 * it. The project list's head is at base size and its icons 16px at every width. On a phone, the
 * keyboard shrinks the app rather than panning it.
 */

import type { Locator, Page } from '@playwright/test';
import { barColour, servedThemeColours } from '../support/browser-bar';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import type { ShellPage } from '../support/page-objects/shell-page';
import { projectAddress } from '../support/projects';
import { PHONE_ZOOM, setDesktopViewport } from '../support/screen';

const PHONE = { width: 390, height: 844 };
/** The top bar's blue, #568ed2, as the browser computes it. */
const TOP_BAR_COLOUR = 'rgb(86, 142, 210)';

/** A colour as the browser computes it, from the page's tokens: `hsl(var(--side))`. */
function colourOf(page: Page, colour: string): Promise<string> {
  return page.evaluate((css) => {
    const probe = document.createElement('div');
    probe.style.backgroundColor = css;
    document.body.append(probe);
    const computed = getComputedStyle(probe).backgroundColor;
    probe.remove();
    return computed;
  }, colour);
}

/** The project list's head at base size, the one scale's 15px on a phone too, and its plus's and menu's icons at 16px. */
async function expectListHead(head: Locator): Promise<void> {
  await expect(head).toHaveCSS('font-size', '15px');
  // 16px as the page draws it at its zoom.
  for (const icon of await head.locator('.btn-icon svg.icon').all()) {
    const { width, height } = await icon.evaluate((svg) => getComputedStyle(svg));
    expect(parseFloat(width)).toBeCloseTo(16, 1);
    expect(parseFloat(height)).toBeCloseTo(16, 1);
  }
  // The plus alone: Archived is a row at the list's foot.
  await expect(head.locator('.btn-icon svg.icon')).toHaveCount(1);
}

interface Frame {
  /** The drawer's left edge. */
  x: number;
  scrimOpacity: number;
}

/**
 * Presses `press` and reads the drawer and its scrim as the frame changes, before the page paints:
 * where it moves, where it starts.
 */
function pressAndRead(shell: ShellPage, press: string): Promise<Frame> {
  return shell.app.evaluate(
    (app, selector) =>
      new Promise<Frame>((resolve) => {
        const drawer = app.querySelector('.tabs')!;
        const scrim = app.querySelector('.drawer-scrim')!;
        const observer = new MutationObserver(() => {
          observer.disconnect();
          resolve({ x: drawer.getBoundingClientRect().x, scrimOpacity: Number(getComputedStyle(scrim).opacity) });
        });
        observer.observe(app, { attributeFilter: ['data-drawer'] });
        document.querySelector<HTMLElement>(selector)!.click();
      }),
    press,
  );
}

const TOGGLE = '[data-testid="shell.drawer-toggle"]';
const SCRIM = '[data-testid="shell.scrim"]';

test.describe('The frame off a phone', () => {
  test('stands the top bar over the side column beside the centre, with no drawer, the browser’s bar the top bar’s colour', async ({
    people,
    shell,
    projectList,
  }) => {
    await people.signIn();
    await shell.open('/profile');

    await expect(shell.topBar).toBeVisible();
    await expect(shell.drawerToggle).toHaveCount(0);
    await expect(shell.homeHead).toHaveCount(0);
    await expect(shell.homeButton).toHaveCount(0);
    await expect(shell.scrim).toHaveCount(0);
    await expect(shell.side).toBeVisible();
    const top = (await shell.topBar.boundingBox())!;
    const side = (await shell.side.boundingBox())!;
    const centre = (await shell.centre.boundingBox())!;
    // The lists' width until set (F175.7).
    expect(side.width).toBe(300);
    expect(side.y).toBe(top.y + top.height);
    expect(centre.x).toBeGreaterThanOrEqual(side.x + side.width);
    expect(await shell.browserBarColour()).toBe(TOP_BAR_COLOUR);

    await expectListHead(projectList.head);
  });
});

test.describe('The frame at the narrow width', () => {
  test.use({ viewport: { width: 1100, height: 800 } });

  test('stands the top bar over the centre, the drawer’s toggle its first part in the bar’s white; the drawer opens from it under the top bar, with no head, behind its scrim, which closes it; at 1200 px the side column stands again', async ({
    page,
    people,
    shell,
  }) => {
    await people.signIn();
    // At a stable address: the bare address moves on to a project, which closes the drawer.
    await shell.open('/profile');

    await expect(shell.topBar).toBeVisible();
    await expect(shell.side).toBeHidden();
    await expect(shell.scrim).toBeHidden();
    await expect(shell.homeHead).toHaveCount(0);
    await expect(shell.drawerToggle).toHaveCount(1);
    await expect(shell.topBar.getByTestId('shell.drawer-toggle')).toBeVisible();
    await expect(shell.drawerToggle).toHaveAccessibleName('Projects');
    await expect(shell.drawerToggle).toHaveAttribute('aria-expanded', 'false');
    await expect(shell.drawerToggle).toHaveCSS('color', 'rgb(255, 255, 255)');
    const first = await shell.topBar.evaluate((bar) => bar.querySelector('button, a[href], input, select, [tabindex]')?.getAttribute('data-testid'));
    expect(first).toBe('shell.drawer-toggle');
    const [top, toggle, brand, centre] = await Promise.all(
      [shell.topBar, shell.drawerToggle, shell.brand, shell.centre].map(async (locator) => (await locator.boundingBox())!),
    );
    expect(toggle.width).toBe(36);
    expect(toggle.x + 8).toBeCloseTo(20, 0);
    expect(toggle.x + toggle.width).toBeLessThanOrEqual(brand.x);
    expect(centre).toMatchObject({ x: 0, y: top.y + top.height, width: 1100 });

    await shell.drawerToggle.click();
    await expect(shell.drawerToggle).toHaveAttribute('aria-expanded', 'true');
    await expect.poll(async () => (await shell.side.boundingBox())?.x).toBe(0);
    expect(await shell.side.boundingBox()).toMatchObject({ y: top.y + top.height, width: 300 });
    await expect(shell.side).toHaveCSS('background-color', await colourOf(page, 'hsl(var(--side))'));
    await expect(shell.side).toHaveCSS('border-right-width', '0px');
    await expect(shell.scrim).toBeVisible();
    await expect(shell.scrim).toHaveCSS('opacity', '1');
    // The top bar lies over the drawer: its toggle takes the press that closes it.
    expect(await shell.drawerToggle.evaluate((button) => {
      const box = button.getBoundingClientRect();
      return button.contains(document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2));
    })).toBe(true);
    await shell.drawerToggle.click();
    await expect(shell.side).toBeHidden();

    await shell.drawerToggle.click();
    await expect(shell.side).toBeInViewport();
    await shell.scrim.click({ position: { x: 600, y: 300 } });
    await expect(shell.side).toBeHidden();
    await expect(shell.scrim).toBeHidden();
    await expect(shell.drawerToggle).toHaveAttribute('aria-expanded', 'false');

    await page.setViewportSize({ width: 1200, height: 800 });
    await expect(shell.drawerToggle).toHaveCount(0);
    await expect(shell.scrim).toHaveCount(0);
    await expect(shell.side).toBeVisible();
    expect((await shell.side.boundingBox())!.width).toBe(300);
    await page.setViewportSize({ width: 744, height: 800 });
    await expect(shell.drawerToggle).toBeVisible();
    await expect(shell.side).toBeHidden();
  });

  test('switching projects from the drawer closes it, and Back finds it closed', async ({ page, people, projects, projectList, shell }) => {
    const me = await people.signIn();
    const aId = await projects.make({ name: makeUnique('A'), members: [me.handle!] });
    const b = makeUnique('B');
    const bId = await projects.make({ name: b, members: [me.handle!] });
    await projectList.open(aId);

    await shell.drawerToggle.click();
    await expect(shell.side).toBeVisible();
    await projectList.tab(b).click();
    await expect(page).toHaveURL(projectAddress(bId));
    await expect(shell.side).toBeHidden();
    await expect(shell.scrim).toBeHidden();

    await page.goBack();
    await expect(page).toHaveURL(projectAddress(aId));
    await expect(shell.side).toBeHidden();
  });

  test('stands the drawer on the list’s tint with no rule at its edge, the page behind it darkening as far as it has come', async ({
    page,
    people,
    shell,
  }) => {
    await people.signIn();
    // At a stable address: the bare address moves on to a project, which closes the drawer.
    await shell.open('/profile');
    await expect(shell.scrim).toBeHidden();

    await shell.drawerToggle.click();
    await expect(shell.side).toBeInViewport();
    await expect(shell.scrim).toBeVisible();
    await expect(shell.scrim).toHaveCSS('opacity', '1');
    await expect(shell.side).toHaveCSS('border-right-width', '0px');
    for (const [scheme, scrim] of [
      ['light', 'rgba(0, 0, 0, 0.3)'],
      ['dark', 'rgba(0, 0, 0, 0.8)'],
    ] as const) {
      await page.emulateMedia({ colorScheme: scheme });
      await expect(page.locator('html')).toHaveAttribute('data-theme', scheme);
      await expect(shell.side).toHaveCSS('background-color', await colourOf(page, 'hsl(var(--side))'));
      await expect(shell.scrim).toHaveCSS('background-color', scrim);
    }

    // Halfway in, the page half as dark.
    await shell.app.evaluate((app) => {
      app.style.transition = 'none';
      app.style.setProperty('--drawer', '0.5');
    });
    expect(await shell.side.evaluate((drawer) => drawer.getBoundingClientRect().x)).toBeCloseTo(-0.5 * 1.05 * 300, 1);
    await expect(shell.scrim).toHaveCSS('opacity', '0.5');
    await shell.app.evaluate((app) => app.removeAttribute('style'));

    // Pressed beside the drawer, which covers its left 300px, the scrim closes it.
    await shell.scrim.click({ position: { x: 350, y: 300 } });
    await expect(shell.side).toBeHidden();
    await expect(shell.scrim).toBeHidden();
    await expect(shell.drawerToggle).toHaveAttribute('aria-expanded', 'false');
  });

  test('slides the drawer in and out as the page darkens and lightens, and under reduced motion opens and closes it at once', async ({
    page,
    people,
    shell,
  }) => {
    await people.signIn();
    // At a stable address: the bare address moves on to a project, which closes the drawer.
    await shell.open('/profile');
    // The suite's pages reduce motion (fixtures-infrastructure.ts): this one moves first.
    await page.emulateMedia({ reducedMotion: 'no-preference' });

    // It starts where it was, and moves.
    const opening = await pressAndRead(shell, TOGGLE);
    expect(opening.x).toBeCloseTo(-1.05 * 300, 0);
    expect(opening.scrimOpacity).toBe(0);
    await expect.poll(async () => (await shell.side.boundingBox())?.x).toBe(0);
    await expect(shell.scrim).toHaveCSS('opacity', '1');
    const closing = await pressAndRead(shell, SCRIM);
    expect(closing.x).toBe(0);
    expect(closing.scrimOpacity).toBe(1);
    await expect(shell.side).toBeHidden();
    await expect(shell.scrim).toBeHidden();

    await page.emulateMedia({ reducedMotion: 'reduce' });
    const opened = await pressAndRead(shell, TOGGLE);
    expect(opened.x).toBe(0);
    expect(opened.scrimOpacity).toBe(1);
    await expect(shell.side).toBeVisible();
    const closed = await pressAndRead(shell, SCRIM);
    expect(closed.x).toBeCloseTo(-1.05 * 300, 0);
    expect(closed.scrimOpacity).toBe(0);
    await expect(shell.side).toBeHidden();
    await expect(shell.side).toHaveCSS('visibility', 'hidden');
  });
});

test.describe('The frame on a phone', () => {
  test.use({ viewport: PHONE });

  test('has no top bar and no drawer: a project’s head is the page’s top, the arrow to the home its first part, and the profile page has the arrow where the head’s stands', async ({
    people,
    projects,
    projectHead,
    profile,
    shell,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Frame'), members: [me.handle!] });
    await projectHead.open(project);

    await expect(shell.topBar).toHaveCount(0);
    await expect(shell.drawerToggle).toHaveCount(0);
    await expect(shell.side).toHaveCount(0);
    await expect(shell.scrim).toHaveCount(0);
    expect(await projectHead.root.boundingBox()).toMatchObject({ x: 0, y: 0, width: PHONE.width });
    await expect(shell.homeButton).toHaveCount(1);
    await expect(projectHead.root.getByTestId('shell.home-button')).toBeVisible();
    await expect(shell.homeButton).toHaveAccessibleName('All projects');
    const first = await projectHead.root.evaluate((head) => head.querySelector('button, a[href], input, select, [tabindex]')?.getAttribute('data-testid'));
    expect(first).toBe('shell.home-button');
    const inHead = (await shell.homeButton.boundingBox())!;
    expect(inHead.x + inHead.width).toBeLessThanOrEqual((await projectHead.name.boundingBox())!.x);
    expect(inHead.width).toBeCloseTo(36 * PHONE_ZOOM, 1);

    await shell.open('/profile');
    await expect(profile.root).toBeVisible();
    await expect(shell.homeButton).toHaveCount(1);
    const alone = (await shell.homeButton.boundingBox())!;
    expect(alone.x).toBeCloseTo(inHead.x, 0);
    expect(alone.y).toBeCloseTo(inHead.y, 0);
    expect(alone.width).toBe(inHead.width);
    expect((await profile.root.boundingBox())!.y).toBeGreaterThanOrEqual(alone.y + alone.height);
  });

  test('opens on the home, its head the top bar’s block of colour, a project head’s height, its avatar opening the profile menu, the list’s head at base size', async ({
    page,
    people,
    projectList,
    shell,
  }) => {
    await people.signIn({ name: 'Ada Example' });
    await shell.open('/');
    await expect(shell.home).toBeVisible();

    expect(await shell.homeHead.boundingBox()).toMatchObject({ x: 0, y: 0, width: PHONE.width });
    expect((await shell.homeHead.boundingBox())!.height).toBeCloseTo(52 * PHONE_ZOOM, 1);
    await expect(shell.homeHead).toHaveCSS('background-color', await colourOf(page, 'hsl(var(--primary))'));
    await expect(shell.homeBrand).toHaveText('Pilot');
    await expect(shell.homeBrand).toHaveCSS('color', 'rgb(255, 255, 255)');
    await expect(shell.homeBrand.locator('img.logo')).toHaveAttribute('src', '/logo.png');
    await expect(shell.avatar).toHaveText('AE');
    await expectListHead(projectList.head);

    await shell.user.click();
    await expect(shell.profileName).toHaveText('Ada Example');
    await expect(shell.theme).toBeVisible();
    await expect(shell.profileMenu.getByRole('menuitem')).toHaveText(['Profile', 'Sign out']);
    await shell.profileItem.click();
    await expect(page).toHaveURL('/profile');
    await expect(shell.home).toHaveCount(0);
  });

  test('paints the browser’s own bar in the bottom tabs’ tint, in either scheme, one colour with a project’s head and its tabs, and in the top bar’s again off a phone', async ({
    page,
    people,
    projects,
    projectHead,
    phoneTabs,
    shell,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Bar'), members: [me.handle!] });
    await projectHead.open(project);

    for (const scheme of ['light', 'dark'] as const) {
      await page.emulateMedia({ colorScheme: scheme });
      await expect(page.locator('html')).toHaveAttribute('data-theme', scheme);
      const tint = await colourOf(page, 'hsl(var(--side))');
      await expect.poll(() => shell.browserBarColour()).toBe(tint);
      await expect(projectHead.root).toHaveCSS('background-color', tint);
      await expect(phoneTabs.root).toHaveCSS('background-color', tint);
    }

    await page.setViewportSize({ width: 1280, height: 720 });
    await expect(shell.topBar).toBeVisible();
    await expect.poll(() => shell.browserBarColour()).toBe(TOP_BAR_COLOUR);
  });

  test('the page as served names the bar’s colours, before any script runs: the tabs’ tint of each scheme on a phone, the top bar’s off it', async ({
    page,
    people,
    shell,
  }) => {
    await people.signIn();
    await shell.open('/profile');
    const served = await servedThemeColours(page);
    expect(served).toHaveLength(3);

    for (const scheme of ['light', 'dark'] as const) {
      await page.emulateMedia({ colorScheme: scheme });
      await expect(page.locator('html')).toHaveAttribute('data-theme', scheme);
      expect(await barColour(page, served)).toBe(await colourOf(page, 'hsl(var(--side))'));
    }

    await page.setViewportSize({ width: 1280, height: 720 });
    await expect(shell.topBar).toBeVisible();
    for (const scheme of ['light', 'dark'] as const) {
      await page.emulateMedia({ colorScheme: scheme });
      await expect(page.locator('html')).toHaveAttribute('data-theme', scheme);
      expect(await barColour(page, served)).toBe(TOP_BAR_COLOUR);
    }
  });
});

test.describe('A phone on its side', () => {
  const SIDEWAYS = { width: 915, height: 412 };
  test.use({ viewport: SIDEWAYS, hasTouch: true });

  test('is a phone, as it is upright, and never at the narrow width', async ({ page, people, shell }) => {
    await people.signIn();
    await shell.open('/profile');
    await expect(shell.homeButton).toBeVisible();
    await expect(shell.topBar).toHaveCount(0);
    await expect(shell.drawerToggle).toHaveCount(0);

    // Turned upright and back, the screen turning with the window.
    await page.setViewportSize({ width: SIDEWAYS.height, height: SIDEWAYS.width });
    await expect(shell.homeButton).toBeVisible();
    await expect(shell.topBar).toHaveCount(0);
    await page.setViewportSize(SIDEWAYS);
    await expect(shell.homeButton).toBeVisible();
    await expect(shell.topBar).toHaveCount(0);
    await expect(shell.drawerToggle).toHaveCount(0);
  });
});

test.describe('A desktop window', () => {
  test('takes the phone’s frame below 744 px and the narrow width’s from 744 px, and none of the phone’s however short', async ({ page, people, shell }) => {
    await people.signIn();
    await setDesktopViewport(page, { width: 743, height: 800 });
    await shell.open('/profile');
    await expect(shell.homeButton).toBeVisible();
    await expect(shell.topBar).toHaveCount(0);

    await setDesktopViewport(page, { width: 744, height: 800 });
    await expect(shell.drawerToggle).toBeVisible();
    await expect(shell.homeButton).toHaveCount(0);

    await setDesktopViewport(page, { width: 1280, height: 420 });
    await expect(shell.topBar).toBeVisible();
    await expect(shell.side).toBeVisible();
    await expect(shell.drawerToggle).toHaveCount(0);
    await expect(shell.homeButton).toHaveCount(0);
  });
});

test.describe('The phone’s keyboard', () => {
  test('shrinks the app, the viewport resizing its content, where Chrome would pan the page', async ({ people, shell, page }) => {
    await people.signIn();
    await shell.open('/profile');

    const viewport = await page.locator('meta[name="viewport"]').getAttribute('content');
    expect(viewport!.split(',').map((part) => part.trim())).toContain('interactive-widget=resizes-content');
  });
});
