/**
 * The usage ring as this page has it (F196): right before the avatar in the top bar and in the head of a phone's home,
 * where the gold bar's badges give way before it. On a phone its popover spans the page under the head, and what has the
 * focus in it is outlined as on the page's own surface, where what stands on the bar's blue is outlined in white. How the
 * ring and its popover are drawn is Agents', whose they are: the tests of pilot-agents-ui. That the ring moves with each
 * poll and each overrule needs today's app, in whose browser suite that is.
 */

import { UsageButton, type Usage } from 'pilot-agents-ui';
import { usageOf } from 'pilot-agents-ui/testing/usage';
import { LAYERS } from 'pilot-ui';
import { boxOf } from 'pilot-ui/testing/boxes';
import { stopClock } from 'pilot-ui/testing/clock';
import { cssColour } from 'pilot-ui/testing/colours';
import { describe, expect, test } from 'vitest';
import { page, userEvent, type Locator } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { AvatarMenu } from '@/components/shell/avatar-menu';
import { HomeHead, TopBar } from '@/components/shell/bars';
import { BarEntries } from '@/components/shell/entries';
import { GoldBadges } from '@/components/shell/gold-bar';
import { WindowFrame } from '@/components/shell/window-frame';
import type { Entry } from '@/lib/apps';
import type { Condition } from '@/lib/conditions';
import { FIVE_HOUR_HALT, OUTAGE, THAT_AFTERNOON, UPDATE, WEEK_HALT } from '@/testing/conditions';
import { person } from '@/testing/people';

const PHONE = { width: 390, height: 844 };
/** A phone's zoom until a step is picked, 107 %. */
const ZOOM = 32 / 30;
/** The ring's size, and its distance from the avatar, in the page's pixels. */
const SIZE = 30.7;
const GAP = 10;
const AMBER = 'hsl(36 95% 66%)';
const ENTRIES: Entry[] = ['Harbour', 'Ships', 'Charts'].map((title) => ({ title, address: `/${title}`, phone: true, icon: '<svg viewBox="0 0 24 24"></svg>' }));
const nothing = () => undefined;

interface HeadProps {
  usage: Usage;
  conditions?: Condition[];
}

const ring = (usage: Usage) => <UsageButton usage={usage} onPress={nothing} held={null} layer={LAYERS.popover - 1} />;
const menu = <AvatarMenu self={person()} onProfile={nothing} onSignOut={nothing} />;

const Bar = ({ usage, conditions = [] }: HeadProps) => (
  <WindowFrame>
    <div className="own-part">
      <TopBar
        entries={<BarEntries entries={ENTRIES} current={ENTRIES[0]} dots={[]} onGo={nothing} addressOf={({ address }) => address} />}
        badges={<GoldBadges conditions={conditions} onPress={() => Promise.reject(new Error('A button was pressed'))} />}
        ring={ring(usage)}
        menu={menu}
      />
    </div>
  </WindowFrame>
);

const Head = ({ usage }: HeadProps) => (
  <WindowFrame>
    <div className="own-part">
      <HomeHead ring={ring(usage)} menu={menu} />
    </div>
  </WindowFrame>
);

/** The ring drawn on a screen, by its parts, with what stands beside it. */
const ringOf = (screen: Awaited<ReturnType<typeof render>>) => {
  const own = screen.getByTestId('shell.usage');
  return {
    ring: own,
    track: own.css('.track'),
    arc: own.getByTestId('shell.usage.arc'),
    notch: own.getByTestId('shell.usage.notch'),
    popover: screen.getByTestId('shell.usage.popover'),
    avatar: screen.getByTestId('app-shell.topbar.user'),
  };
};

const strokeOf = (part: Locator) => getComputedStyle(part.element()).stroke;

describe('The usage ring', () => {
  test('stands right before the avatar at the desk’s and the narrow width, with every gold badge up, which give way before it', async () => {
    stopClock(THAT_AFTERNOON);
    const screen = await render(<Bar usage={usageOf({ share: 0.92 })} conditions={[OUTAGE, UPDATE, WEEK_HALT, FIVE_HOUR_HALT]} />);
    const { ring, avatar } = ringOf(screen);
    const badges = screen.getByTestId('shell.gold-badges');
    const words = badges.getByTestId('shell.gold-badges.badge.words');
    // Room for every badge's words; the desk's least; the narrow width's least.
    for (const width of [1920, 1200, 744]) {
      await page.viewport(width, 800);
      const at = `at ${width}px`;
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
  });

  test('stands on a phone in the home’s head, beside the avatar, in the top bar’s colours', async () => {
    await page.viewport(PHONE.width, PHONE.height);
    const screen = await render(<Head usage={usageOf({ share: 0.8 })} />);
    const { ring, track, arc, notch, avatar } = ringOf(screen);
    await expect.element(ring).toHaveAccessibleName('The week’s usage: 80% of the quota');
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
    const screen = await render(<Head usage={usageOf()} />);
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
    ['the top bar', { width: 1280, height: 720 }, Bar],
    ['a phone’s home’s head', PHONE, Head],
  ])('has the focus in its popover outlined in the theme’s ring and not in the white of the bar, which is the ring’s own, in %s', async (_, { width, height }, Around) => {
    await page.viewport(width, height);
    const ahead: Usage['ahead'] = { ahead_of: 0.9, offers: [{ kind: 'run_out', target: null }], given: null };
    const { ring, popover } = ringOf(await render(<Around usage={usageOf({ ahead })} />));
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
