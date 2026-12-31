/**
 * The gold bar's badges in the top bar (F125, F111): after the screens' tabs, on the bar's middle,
 * the project list and the centre right under the bar as without them; and where the bar is too
 * short for the tabs and every badge, the badges give way first ("Badges first", F175.1), each its
 * icon alone, as before in a page that is hidden and shown again. What a badge says is gold-bar-look.browser.test.tsx's and gold-bar.browser.test.tsx's,
 * and that the bar has them as the conditions turn, tests/shell/gold-bar.spec.ts's.
 */

import { describe, expect, test } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { UsageButton } from 'pilot-agents-ui';
import { DeskBody } from '@/components/shell/desk-frame';
import { DrawerButton } from '@/components/shell/drawer';
import { AvatarMenu } from '@/components/shell/profile-menu';
import { ScreenTabs } from '@/components/shell/screen-nav';
import { TopBarFrame } from '@/components/shell/top-bar';
import { WindowFrame } from '@/components/shell/window-frame';
import type { Condition } from '@/hooks/use-conditions';
import type { Screens } from '@/hooks/use-screens';
import { APP_LAYERS } from '@/lib/keys';
import { boxOf } from 'pilot-ui/testing/boxes';
import { stopClock } from 'pilot-ui/testing/clock';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { FIVE_HOUR_HALT, OUTAGE, THAT_AFTERNOON, weekHalt } from '@/testing/conditions';
import { mount } from '@/testing/mount';
import { person } from '@/testing/people';

const SCREENS: Screens = {
  shown: 'projects',
  drawn: { chat: false, dashboard: false },
  href: { projects: '/profile', chat: '/profile#chat/', dashboard: '/profile#dash' },
};
const nothing = () => undefined;

/** The frame off a phone under these conditions, every part of the top bar in it, the drawer's toggle where asked for. */
async function frame(first: Condition[], { toggle = false } = {}) {
  stopClock(THAT_AFTERNOON);
  const under = (conditions: Condition[]) => (
    <WindowFrame>
      <div className="screen-stack">
        <TopBarFrame
          toggle={toggle && <DrawerButton drawer={{ open: false, toggle: nothing }} tinted={false} />}
          tabs={<ScreenTabs screens={SCREENS} dot={false} />}
          conditions={conditions}
          onOverrule={() => Promise.reject(new Error('An overrule was made'))}
          ring={<UsageButton usage={undefined} onPress={nothing} held={null} layer={APP_LAYERS.usage} />}
          menu={<AvatarMenu self={person()} onProfile={nothing} onSignOut={nothing} />}
        />
        <DeskBody away={false} drawer={null} list={null}>
          {null}
        </DeskBody>
      </div>
    </WindowFrame>
  );
  const screen = await mount(under(first));
  const badges = screen.getByTestId('shell.gold-badges');
  return {
    /** Draws it anew under other conditions. */
    redraw: (conditions: Condition[]) => screen.rerender(under(conditions)),
    bar: screen.getByTestId('app-shell.topbar'),
    tabs: screen.getByTestId('shell.screens'),
    side: screen.getByTestId('shell.side'),
    centre: screen.getByTestId('shell.centre'),
    badge: (code: Condition['code']) => badges.css(`[data-testid="shell.gold-badges.badge"][data-condition="${code}"]`),
    /** How wide each badge's words are drawn. */
    words: () => badges.getByTestId('shell.gold-badges.badge.words').elements().map((each) => each.getBoundingClientRect().width),
    popover: screen.getByTestId('shell.gold-badges.popover'),
  };
}

describe('The gold bar’s badges', () => {
  test('stand in the top bar after the screens’ tabs, on its middle, the project list and the centre right under the bar', async () => {
    const { bar, tabs, side, centre, badge } = await frame([OUTAGE]);
    const [top, screens, own, list, middle] = [bar, tabs, badge('outage'), side, centre].map(boxOf);
    expect(own.x).toBeCloseTo(screens.right + 16, 0);
    expect(own.y + own.height / 2).toBeCloseTo(top.y + top.height / 2, 0);
    expect(list.y).toBeCloseTo(top.bottom, 0);
    expect(middle.y).toBeCloseTo(list.y, 0);
  });

  test('give way first where the top bar is too short for the tabs and every badge: each its icon alone, its words in its title and popover; its words again where the bar has room', async () => {
    await page.viewport(1199, 800);
    const { bar, tabs, badge, words, popover } = await frame([weekHalt(), FIVE_HOUR_HALT], { toggle: true });
    const [week, fiveHour] = [badge('week_halt'), badge('five_hour_halt')];
    expect(words()).toHaveLength(2);
    for (const width of words()) expect(width).toBeGreaterThan(100);
    // The width the bar needs with the words: the window's, less what its spacer takes.
    const need = 1199 - boxOf(bar.css('.spacer')).width;
    expect(need).toBeGreaterThan(920);
    const own = boxOf(tabs);

    // Too short: each badge its icon alone, its words its title's and its popover's; the tabs as they were.
    const short = Math.floor(need) - 10;
    await page.viewport(short, 800);
    await expect.poll(words).toEqual([1, 1]);
    for (const each of [week, fiveHour]) expect(boxOf(each).width).toBeLessThan(60);
    await expect.element(fiveHour).toHaveAttribute('title', expect.stringMatching(/^Work items have been halted at the five-hour usage limit since 12:00\. 80% of the five-hour window’s quota is used\. .+ go on\.$/));
    await expect.element(fiveHour).toHaveTextContent('Halted at the five-hour limit since 12:00');
    expect(boxOf(tabs)).toEqual(own);
    expect(bar.element().lastElementChild!.getBoundingClientRect().right).toBeLessThanOrEqual(short - 20);
    await week.click();
    await expect.element(popover).toMatchTextContent(/^Work items have been halted at the week’s usage limit since 12:00\. 92% of the week’s quota is used\. /);
    await userEvent.keyboard('{Escape}');

    // Room again: the words.
    await page.viewport(Math.ceil(need) + 10, 800);
    await expect.poll(() => words().every((width) => width > 100)).toBe(true);
  });

  test('stand with their words or as their icons alone, as the bar has the room, in a page hidden and shown again under other conditions', async () => {
    await page.viewport(1199, 800);
    const { bar, words, redraw } = await frame([weekHalt()], { toggle: true });
    const whole = () => words().every((width) => width > 100);
    const { className } = bar.css('.gold-badges').element();
    expect(whole()).toBe(true);
    await hidePage();
    expect(bar.css('.gold-badges').element().className).toBe(className);
    await showPage();
    expect(whole()).toBe(true);

    // Room for the one badge's words, and not for two.
    await page.viewport(Math.ceil(1199 - boxOf(bar.css('.spacer')).width) + 20, 800);
    await expect.poll(whole).toBe(true);
    await hidePage();
    await redraw([weekHalt(), FIVE_HOUR_HALT]);
    await showPage();
    expect(words()).toEqual([1, 1]);

    await hidePage();
    await redraw([weekHalt()]);
    await showPage();
    expect(words()).toHaveLength(1);
    expect(whole()).toBe(true);
  });
});
