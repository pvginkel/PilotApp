/**
 * The phone's home under a finger (F98.5, F98.6, F1.8, F128.2): the project list as the side column has
 * it, under the home's head, its groups closed and no project marked as on screen; its find field, and a
 * view's over it, each cleared by Esc, which leaves the home and the view open; and the tint of a dropped
 * connection over it all (F149). That the bare address is the home, what a row and a view of it open and
 * how Back, Esc and a reload leave them are tests/projects/phone-home.spec.ts's.
 */

import { useNavigate, useRouterState } from '@tanstack/react-router';
import { describe, expect, test } from 'vitest';
import { page, userEvent, type Locator } from 'vitest/browser';
import { HomeFrame, HomeView } from '@/components/projects/phone-home';
import { FoundProjects } from '@/components/projects/project-column';
import { Tint } from '@/components/shell/connection-tint';
import { PhoneBody } from '@/components/shell/phone-frame';
import { WindowFrame } from '@/components/shell/window-frame';
import type { ProjectTab } from '@/hooks/use-projects';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { WholeHomeHead } from '@/testing/heads';
import { mount } from '@/testing/mount';
import { projectTab, Tile, WholeProjectList } from '@/testing/project-list';
import { ShellKeys } from '@/testing/shell-keys';
import { tap } from 'pilot-ui/testing/touch';

const PHONE = { width: 390, height: 844 };

const named = (name: string, over: Partial<ProjectTab> = {}) => projectTab({ id: name, address: name.toLowerCase(), name, ...over });

interface HomeProps {
  projects: ProjectTab[];
  archived?: ProjectTab[];
  /** The connection is down. */
  down?: boolean;
}

/** The home in a phone's frame, or the view its history's entry has over it, as `PhoneHome` draws the two. */
function Home({ projects, archived, down = false }: HomeProps) {
  const view = useRouterState({ select: (state) => state.location.state.homeView });
  const navigate = useNavigate();
  return (
    <>
      <ShellKeys />
      <WindowFrame>
        <div className="screen-stack">
          <PhoneBody conditions={[]} onOverrule={() => Promise.reject(new Error('An overrule was made'))} away={false}>
            {view === undefined ? (
              <HomeFrame head={<WholeHomeHead />} tabs={null}>
                <WholeProjectList projects={projects} onView={(homeView) => void navigate({ to: '/', state: { homeView } })} />
              </HomeFrame>
            ) : (
              <HomeView view={view}>
                <FoundProjects view={view} projects={archived} tile={(project) => <Tile project={project} archived />} />
              </HomeView>
            )}
          </PhoneBody>
        </div>
        {down && <Tint retrying={false} />}
      </WindowFrame>
    </>
  );
}

/** The home on a phone, by its parts. */
async function homeOf(props: HomeProps) {
  await page.viewport(PHONE.width, PHONE.height);
  const screen = await mount(<Home {...props} />);
  return {
    screen,
    home: screen.getByTestId('home'),
    list: screen.getByTestId('home.list'),
    names: () => textsOf(screen.getByTestId('projects.tab.name')),
  };
}

/** A finger's tap on the middle of an element. */
function tapOn(locator: Locator) {
  const { x, y, width, height } = boxOf(locator);
  return tap({ x: x + width / 2, y: y + height / 2 });
}

describe('The phone’s home', () => {
  test('has the list under its head, its groups closed and no row on screen, a row its name, its status icon, the running one pulsing, its step, its badge and its donut, and no ticket', async () => {
    const going = { done: 0, total: 1, in_progress: ['Pitch the tent'] };
    const { screen, home, list, names } = await homeOf({
      projects: [
        named('Camping', { ticket: 'PL-7', status: 'waiting_on_you', badge: { count: 1, urgent: false, folded: 0 }, progress: going }),
        named('Garden', { status: 'running', progress: going }),
        named('Orchard', { member: false }),
      ],
    });
    await expect.element(home).toBeVisible();
    expect(boxOf(list).y).toBeGreaterThanOrEqual(boxOf(screen.getByTestId('shell.home-head')).bottom);
    const head = list.getByTestId('projects.head');
    expect(head.element().textContent).toBe('');
    await expect.element(head.getByTestId('projects.find')).toBeVisible();
    await expect.element(head.getByTestId('projects.new')).toBeVisible();

    const [row, running] = [0, 1].map((at) => list.getByTestId('projects.tab').nth(at));
    await expect.element(row.getByTestId('projects.tab.name')).toHaveTextContent('Camping');
    expect(row.getByTestId('projects.tab.ticket').query()).toBeNull();
    await expect.element(row).not.toMatchTextContent('PL-7');
    await expect.element(row.getByTestId('projects.tab.step')).toHaveTextContent('Pitch the tent');
    await expect.element(row.getByTestId('projects.tab.badge')).toHaveTextContent('1');
    await expect.element(row.getByTestId('projects.tab.ring')).toBeVisible();
    await expect.element(row.getByTestId('projects.tab.status-icon')).toBeVisible();
    const pulse = running.getByTestId('projects.tab.status-icon.rest');
    await expect.element(pulse).toHaveAttribute('data-glyph', 'running');
    expect(getComputedStyle(pulse.element()).animationName).toBe('live-pulse');
    expect(list.css('[aria-current="page"]').query()).toBeNull();

    // Each group closed until opened.
    const others = list.getByTestId('projects.group.others.toggle');
    await expect.element(others).toHaveAttribute('aria-expanded', 'false');
    expect(names()).toEqual(['Camping', 'Garden']);
    await tapOn(others);
    expect(names()).toEqual(['Camping', 'Garden', 'Orchard']);
  });

  test('has the list’s own head, its field filtering the home’s list, Esc clearing it and leaving the home', async () => {
    const { home, list, names } = await homeOf({ projects: [named('Lake'), named('Hill')] });
    const find = list.getByTestId('projects.head').getByTestId('projects.find');
    await expect.element(list.getByTestId('projects.new')).toBeVisible();
    await find.fill('hill');
    expect(names()).toEqual(['Hill']);
    await find.fill('no such project');
    await expect.element(list.getByTestId('projects.none')).toHaveTextContent('No project matches “no such project”');

    await userEvent.keyboard('{Escape}');
    await expect.element(find).toHaveValue('');
    expect(names()).toEqual(['Lake', 'Hill']);
    await expect.element(home).toBeVisible();
  });

  test('has Finished and Archived at its foot; a view’s find field filters it, Esc clearing the field and leaving the view open', async () => {
    const { screen, home, list, names } = await homeOf({ projects: [named('Lake')], archived: [named('Harbour'), named('Beacon')] });
    const foot = list.getByTestId('projects.foot').getByRole('button');
    expect(textsOf(foot)).toEqual(['Finished', 'Archived']);

    await tapOn(foot.nth(1));
    const view = screen.getByTestId('projects.archived');
    const find = view.getByTestId('projects.archived.find');
    await find.fill('beacon');
    expect(names()).toEqual(['Beacon']);
    await find.fill('no such project');
    await expect.element(view.getByTestId('projects.archived.none')).toHaveTextContent('No project matches “no such project”');

    await userEvent.keyboard('{Escape}');
    await expect.element(find).toHaveValue('');
    await expect.element(view).toBeVisible();
    expect(names()).toEqual(['Harbour', 'Beacon']);
    expect(home.query()).toBeNull();
  });

  test('lies under a dropped connection’s tint', async () => {
    const { screen, home } = await homeOf({ projects: [named('Lake')], down: true });
    await expect.element(home).toBeVisible();
    await expect.element(screen.getByTestId('shell.connection.badge')).toBeVisible();
    expect(boxOf(screen.getByTestId('shell.connection'))).toMatchObject({ x: 0, y: 0, ...PHONE });
    const { x, y } = boxOf(screen.getByTestId('shell.home-head'));
    expect(document.elementFromPoint(x + 10, y + 10)?.closest('[data-testid]')?.getAttribute('data-testid')).toBe('shell.connection');
  });
});
