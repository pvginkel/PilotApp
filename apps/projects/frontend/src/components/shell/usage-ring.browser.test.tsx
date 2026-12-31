/**
 * The usage ring as this page has it (F196): right before the avatar in the top bar and in a phone's home's
 * head, where the gold bar's badges give way before it. On a phone its popover spans the page under the head,
 * and what has the focus in it is outlined as on the page's own surface, where what stands on the bar's blue is
 * outlined in white. How the ring and its popover are drawn is Agents', whose they are: the tests of
 * pilot-agents-ui. That the ring moves with each poll and each overrule, on every open page, is
 * tests/shell/usage-ring.spec.ts's.
 */

import { describe, expect, test } from 'vitest';
import { page, userEvent, type Locator } from 'vitest/browser';
import type { Usage } from 'pilot-agents-ui';
import { usageOf } from 'pilot-agents-ui/testing/usage';
import { useNarrow } from '@/hooks/use-narrow';
import { boxOf } from 'pilot-ui/testing/boxes';
import { stopClock } from 'pilot-ui/testing/clock';
import { cssColour } from 'pilot-ui/testing/colours';
import { FIVE_HOUR_HALT, OUTAGE, THAT_AFTERNOON, weekHalt } from '@/testing/conditions';
import { WholeHomeHead, WholeTopBar } from '@/testing/heads';
import { mount } from '@/testing/mount';

const PHONE = { width: 390, height: 844 };
/** A phone's zoom until a step is picked, 107 %. */
const ZOOM = 32 / 30;
/** The ring's size, and its distance from the avatar, in the page's pixels. */
const SIZE = 30.7;
const GAP = 10;
const AMBER = 'hsl(36 95% 66%)';
const named = (percent: number) => `The week’s usage: ${percent}% of the quota`;

/** The four conditions that hold work, all at once. */
const EVERY_CONDITION = [OUTAGE, { ...OUTAGE, code: 'store_update' as const }, weekHalt(), FIVE_HOUR_HALT];

/** The top bar as the window has it, the drawer's toggle in it at the narrow width. */
function Bar({ usage, conditions = [] }: { usage: Usage; conditions?: typeof EVERY_CONDITION }) {
  const drawer = { open: false, toggle: () => undefined };
  return <WholeTopBar usage={usage} conditions={conditions} drawer={useNarrow() ? drawer : null} />;
}

type Screen = Awaited<ReturnType<typeof mount>>;

/** The ring drawn on a screen, by its parts, with what stands beside it. */
const ringOf = (screen: Screen) => {
  const ring = screen.getByTestId('shell.usage');
  return {
    ring,
    track: ring.css('.track'),
    arc: ring.getByTestId('shell.usage.arc'),
    notch: ring.getByTestId('shell.usage.notch'),
    popover: screen.getByTestId('shell.usage.popover'),
    avatar: screen.getByTestId('app-shell.topbar.user'),
  };
};

const strokeOf = (part: Locator) => getComputedStyle(part.element()).stroke;

describe('The usage ring', () => {
  test('stands right before the avatar on every screen, at the desk’s and the narrow width, with every gold badge up, which give way before it', async () => {
    stopClock(THAT_AFTERNOON);
    const screen = await mount(<Bar usage={usageOf({ share: 0.92 })} conditions={EVERY_CONDITION} />);
    const { ring, avatar } = ringOf(screen);
    const badges = screen.getByTestId('shell.gold-badges');
    const words = badges.getByTestId('shell.gold-badges.badge.words');
    // Room for every badge's words; the desk's least; the narrow width's least.
    for (const width of [1920, 1200, 744]) {
      await page.viewport(width, 800);
      for (const name of ['projects', 'chat', 'dashboard']) {
        const tab = screen.getByTestId(`shell.screens.${name}`);
        await tab.click();
        await expect.element(tab).toHaveAttribute('aria-current', 'page');
        const at = `${name} at ${width}px`;
        expect(screen.getByTestId('shell.drawer-toggle').elements(), at).toHaveLength(width === 744 && name === 'projects' ? 1 : 0);
        // Too short a bar takes the badges' words, never the ring.
        await expect.poll(() => words.elements().map((each) => each.getBoundingClientRect().width > 1), { message: at }).toEqual(Array(4).fill(width === 1920));
        const [own, person] = [ring, avatar].map(boxOf);
        expect(own.width, at).toBeCloseTo(SIZE, 1);
        expect(own.height, at).toBeCloseTo(SIZE, 1);
        expect(person.x - own.right, at).toBeCloseTo(GAP, 1);
        expect(own.y + own.height / 2, at).toBeCloseTo(person.y + person.height / 2, 0);
        // The bar's last part ends where its padding starts: nothing ran past it.
        expect(person.right, at).toBeCloseTo(width - 20, 1);
        expect(boxOf(badges).right, at).toBeLessThanOrEqual(own.x);
      }
    }
  });

  test('stands on a phone in the home’s head, beside the avatar, in the top bar’s colours', async () => {
    await page.viewport(PHONE.width, PHONE.height);
    const screen = await mount(<WholeHomeHead usage={usageOf({ share: 0.8 })} />);
    const { ring, track, arc, notch, avatar } = ringOf(screen);
    await expect.element(ring).toHaveAccessibleName(named(80));
    expect(strokeOf(arc)).toBe(cssColour(AMBER));
    expect(strokeOf(track)).toBe('rgba(255, 255, 255, 0.28)');
    expect(strokeOf(notch)).toBe(cssColour('hsl(var(--primary))'));
    const [own, person] = [ring, avatar].map(boxOf);
    expect(own.width).toBeCloseTo(SIZE * ZOOM, 0);
    expect(person.x - own.right).toBeCloseTo(GAP * ZOOM, 0);
    expect(own.y + own.height / 2).toBeCloseTo(person.y + person.height / 2, 0);
  });

  test('has its popover span the page under the home’s head on a phone, 8px in from each side, and 420px at most on its side', async () => {
    await page.viewport(PHONE.width, PHONE.height);
    const screen = await mount(<WholeHomeHead usage={usageOf()} />);
    const { ring, popover } = ringOf(screen);
    await ring.click();
    await expect.element(popover).toBeVisible();
    const [box, head] = [popover, screen.getByTestId('shell.home-head')].map(boxOf);
    expect(box.x).toBeCloseTo(8 * ZOOM, 0);
    expect(box.width).toBeCloseTo(PHONE.width - 16 * ZOOM, 0);
    expect(box.y).toBeCloseTo(head.bottom + 6 * ZOOM, 0);

    await page.viewport(PHONE.height, PHONE.width);
    await expect.poll(() => Math.round(boxOf(popover).width)).toBe(420 * ZOOM);
    expect(boxOf(popover).right).toBeCloseTo(PHONE.height - 8 * ZOOM, 0);
  });

  test.each([
    ['the top bar', { width: 1280, height: 720 }, WholeTopBar],
    ['a phone’s home’s head', PHONE, WholeHomeHead],
  ])('has the focus in its popover outlined in the theme’s ring and not in the white of the bar, which is the ring’s own, in %s', async (_, { width, height }, Head) => {
    await page.viewport(width, height);
    const ahead: Usage['ahead'] = { ahead_of: 0.9, offers: [{ kind: 'run_out', target: null }], given: null };
    const screen = await mount(<Head usage={usageOf({ ahead })} />);
    const { ring, popover } = ringOf(screen);
    const runOut = popover.getByRole('button', { name: 'Run it out' });
    const outlineOf = (part: Locator) => {
      const { outlineStyle, outlineColor } = getComputedStyle(part.element());
      return [outlineStyle, outlineColor];
    };
    await ring.click();
    await userEvent.tab();
    await expect.element(runOut).toHaveFocus();
    expect(outlineOf(runOut)).toEqual(['solid', cssColour('hsl(var(--ring))')]);

    await userEvent.tab({ shift: true });
    await expect.element(ring).toHaveFocus();
    expect(outlineOf(ring)).toEqual(['solid', 'rgb(255, 255, 255)']);
  });
});
