/**
 * The frame on a phone (F98.3, F111): no bar over the screen, whose own head is the page's top, the
 * arrow to the home its first part, a project's; the profile page, which has no head, has the arrow
 * alone where a head's stands; and the home's head is the top bar's block of colour, a project head's
 * height, its avatar opening the profile menu (F98.6). That a phone has neither the top bar nor the
 * drawer, and where the arrow and the menu's Profile go, is tests/projects/phone-home.spec.ts's.
 */

import type { ComponentProps, ReactNode } from 'react';
import { describe, expect, test, vi } from 'vitest';
import { page } from 'vitest/browser';
import { ProfilePage } from '@/components/people/profile-page';
import { PhoneHeadFrame } from '@/components/projects/phone-head';
import { HomeArrow } from '@/components/shell/home-head';
import { PhoneBody } from '@/components/shell/phone-frame';
import { WindowFrame } from '@/components/shell/window-frame';
import { boxOf, textsOf } from '@/testing/boxes';
import { cssColour } from '@/testing/colours';
import { WholeHomeHead } from '@/testing/heads';
import { mount } from '@/testing/mount';
import { InProject, PROJECT_ID } from '@/testing/on-timeline';
import { person } from '@/testing/people';

const PHONE = { width: 390, height: 844 };
/** A phone's zoom until a step is picked, 107 %. */
const ZOOM = 32 / 30;

const nothing = () => undefined;

const PROJECT: ComponentProps<typeof PhoneHeadFrame>['project'] = {
  id: PROJECT_ID,
  address: 'camping',
  url: 'https://pilot.example.com/projects/camping',
  name: 'Camping',
  state: 'open',
  status: 'paused',
  archived: false,
  autopilot: false,
  autopilot_may_take: 0,
  create_refusal: null,
  creator: null,
  estimate: null,
  finished_with: null,
  member: true,
  members: [{ handle: 'ada', name: 'Ada Example', initials: 'AE', avatar_slot: 1 }],
  notes: [],
  open_items: 0,
  progress: { done: 0, in_progress: [], total: 0 },
  repo: null,
  running_work: [],
  stopped_work: [],
  tasks: [],
  ticket: null,
  unattended: false,
};

/** The frame around a screen, nothing holding the work. */
const around = (screen: ReactNode) => (
  <WindowFrame>
    <div className="screen-stack">
      <PhoneBody conditions={[]} onOverrule={() => Promise.reject(new Error('An overrule was made'))} away={false}>
        <InProject>{screen}</InProject>
      </PhoneBody>
    </div>
  </WindowFrame>
);

const arrow = <HomeArrow tinted={false} onHome={nothing} />;

const project = (
  <div className="project-main">
    <PhoneHeadFrame project={PROJECT} home={arrow} warning={null} menu={<button type="button" aria-label="The project’s menu" />} onPlan={nothing} />
  </div>
);

const profile = (
  <>
    <div className="home-bar">{arrow}</div>
    <ProfilePage
      person={person()}
      device={{ unavailable: null, on: false, blocked: false, busy: false, turnOn: nothing, turnOff: nothing }}
      onTurnAlarms={nothing}
      onTurnJoinCalls={nothing}
    />
  </>
);

describe('The frame on a phone', () => {
  test('has a project’s head for the page’s top, the arrow to the home its first part, and on the profile page the arrow where the head’s stands', async () => {
    await page.viewport(PHONE.width, PHONE.height);
    const screen = await mount(around(project));
    const head = screen.getByTestId('project.head');
    const home = screen.getByTestId('shell.home-button');
    expect(boxOf(head)).toMatchObject({ x: 0, y: 0, width: PHONE.width });
    await expect.element(home).toBeVisible();
    await expect.element(home).toHaveAccessibleName('All projects');
    expect(head.element().querySelector('button, a[href], input, select, [tabindex]')).toBe(home.element());
    const inHead = boxOf(home);
    expect(inHead.right).toBeLessThanOrEqual(boxOf(screen.getByTestId('project.name')).x);
    expect(inHead.width).toBeCloseTo(36 * ZOOM, 1);

    await screen.rerender(around(profile));
    await expect.element(screen.getByTestId('profile')).toBeVisible();
    const alone = boxOf(home);
    expect(alone.x).toBeCloseTo(inHead.x, 0);
    expect(alone.y).toBeCloseTo(inHead.y, 0);
    expect(alone.width).toBe(inHead.width);
    expect(boxOf(screen.getByTestId('profile')).y).toBeGreaterThanOrEqual(alone.bottom);
  });

  test('opens on the home, its head the top bar’s block of colour, a project head’s height, its avatar opening the profile menu', async () => {
    await page.viewport(PHONE.width, PHONE.height);
    const onProfile = vi.fn();
    const screen = await mount(
      around(
        <div className="home">
          <WholeHomeHead onProfile={onProfile} />
        </div>,
      ),
    );
    const head = screen.getByTestId('shell.home-head');
    expect(boxOf(head)).toMatchObject({ x: 0, y: 0, width: PHONE.width });
    expect(boxOf(head).height).toBeCloseTo(52 * ZOOM, 1);
    expect(getComputedStyle(head.element()).backgroundColor).toBe(cssColour('hsl(var(--primary))'));
    const brand = head.css('.brand');
    await expect.element(brand).toHaveTextContent('Pilot');
    expect(getComputedStyle(brand.element()).color).toBe('rgb(255, 255, 255)');
    await expect.element(brand.css('img.logo')).toHaveAttribute('src', '/logo.png');

    const user = head.getByTestId('app-shell.topbar.user');
    await expect.element(user.css('.avatar')).toHaveTextContent('AE');
    await user.click();
    await expect.element(screen.getByTestId('shell.profile.name')).toHaveTextContent('Ada Example');
    await expect.element(screen.getByTestId('shell.profile.theme')).toBeVisible();
    const rows = screen.getByTestId('app-shell.topbar.user.dropdown').getByRole('menuitem');
    expect(textsOf(rows)).toEqual(['Profile', 'Sign out']);
    await rows.nth(0).click();
    expect(onProfile).toHaveBeenCalledOnce();
  });
});
