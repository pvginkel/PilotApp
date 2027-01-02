/**
 * The project list in the side column (F1.5 to F1.8): the person's projects first, then Other
 * projects with its count, closed until it is opened or holds the project on screen, then Finished with
 * its count and Archived at its foot; the tab of the project on screen the current one, a finished one
 * marking nothing; its head's find field, which filters every group as one types; and the whole
 * scrolling as one. That the lists come from the server, grouped as it says, and that the chevron
 * outlasts a reload are tests/projects/project-list.spec.ts's; where each part stands is
 * list-grid.browser.test.tsx's.
 */

import { useLocation, useRouter } from '@tanstack/react-router';
import { describe, expect, test, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { DeskBody } from '@/components/shell/desk-frame';
import { WindowFrame } from '@/components/shell/window-frame';
import type { ListView, ProjectTab } from '@/hooks/use-projects';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { cssColour } from 'pilot-ui/testing/colours';
import { mount } from '@/testing/mount';
import { Column, projectTab, WholeProjectList } from '@/testing/project-list';

/** A project at its own address, one of the person's unless its fields say otherwise. */
const named = (name: string, over: Partial<ProjectTab> = {}) => projectTab({ id: name, address: name.toLowerCase().replaceAll(' ', '-'), name, ...over });

/** The list in its column, the project on screen the one at the router's address, and the browser's Back. */
function Listed({ projects, onView }: { projects: ProjectTab[]; onView?: (view: ListView) => void }) {
  const address = useLocation().pathname;
  const { history } = useRouter();
  return (
    <>
      <Column width={300}>
        <WholeProjectList projects={projects} onScreen={projects.find((project) => address === `/projects/${project.address}`)?.id} onView={onView} />
      </Column>
      <button type="button" onClick={() => history.back()}>
        Back
      </button>
    </>
  );
}

/** The list by its parts, the project at `address` on screen. */
async function listOf(projects: ProjectTab[], address = '/', onView?: (view: ListView) => void) {
  const screen = await mount(<Listed projects={projects} onView={onView} />, { at: address });
  const others = screen.getByTestId('projects.group.others');
  return {
    head: screen.getByTestId('projects.head'),
    find: screen.getByTestId('projects.find'),
    none: screen.getByTestId('projects.none'),
    mine: screen.getByTestId('projects.mine'),
    others,
    toggle: screen.getByTestId('projects.group.others.toggle'),
    foot: screen.getByTestId('projects.foot'),
    /** The names on the tabs within `within`, in their order. */
    names: (within: typeof others) => textsOf(within.getByTestId('projects.tab.name')),
    /** The tab named `name`. */
    tab: (name: string) => screen.getByTestId('projects.tab').filter({ has: page.getByText(name, { exact: true }) }),
    back: screen.getByRole('button', { name: 'Back' }),
  };
}

describe('The project list', () => {
  test('has the person’s projects first, then Other projects with its count, closed, then Finished with its count and Archived at its foot; its head holds the find field and New project alone', async () => {
    const { head, mine, others, toggle, foot, names, tab } = await listOf(
      [
        named('Orchard', { member: false }),
        named('Camping'),
        named('Regatta', { state: 'finished', status: null, finished_at: '2026-10-20T09:00:00Z' }),
        named('Garden', { state: 'draft', status: null }),
        named('Recipe box', { member: false }),
      ],
      '/projects/camping',
    );
    // No title and no menu.
    expect(head.element().textContent).toBe('');
    expect(head.getByRole('button').query()).toBeNull();
    expect(head.css('input, a').elements()).toHaveLength(2);
    expect(names(mine)).toEqual(['Camping', 'Garden']);
    await expect.element(toggle).toHaveTextContent('Other projects2');
    // Closed while the project on screen is not in it.
    await expect.element(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(names(others)).toEqual([]);
    // Finished is no group: at the list's foot, under the last group, Finished with its count, then
    // Archived with none.
    expect(textsOf(foot.getByRole('button'))).toEqual(['Finished1', 'Archived']);
    expect(foot.getByTestId('projects.row.archived.count').query()).toBeNull();
    expect(boxOf(foot).y).toBeGreaterThanOrEqual(boxOf(others).bottom);

    await toggle.click();
    await expect.element(toggle).toHaveAttribute('aria-expanded', 'true');
    expect(names(others)).toEqual(['Orchard', 'Recipe box']);
    await expect.element(others.getByText('Orchard')).toBeVisible();
    // The finished project is not in the list.
    expect(tab('Regatta').query()).toBeNull();
    expect(boxOf(foot).y).toBeGreaterThanOrEqual(boxOf(others).bottom);
  });

  test('marks the tab of the project on screen as the current one', async () => {
    const { tab } = await listOf([named('Camping'), named('Garden')], '/projects/camping');
    await expect.element(tab('Camping')).toHaveAttribute('aria-current', 'page');
    await expect.element(tab('Garden')).not.toHaveAttribute('aria-current');
    await tab('Garden').click();
    await expect.element(tab('Garden')).toHaveAttribute('aria-current', 'page');
    await expect.element(tab('Garden')).toHaveAttribute('href', '/projects/garden');
    await expect.element(tab('Camping')).not.toHaveAttribute('aria-current');
  });

  test('opens no view and marks no row for a finished project on screen', async () => {
    const onView = vi.fn();
    const done = named('Regatta', { state: 'finished', status: null, finished_at: '2026-10-20T09:00:00Z' });
    const { head, foot, tab } = await listOf([named('Camping'), done], '/projects/regatta', onView);
    await expect.element(head).toBeVisible();
    expect(onView).not.toHaveBeenCalled();
    expect(tab('Regatta').query()).toBeNull();
    const rows = foot.getByRole('button').elements();
    expect(rows).toHaveLength(2);
    expect(foot.css('[aria-current]').query()).toBeNull();
    const [finished, archived] = rows.map((row) => getComputedStyle(row).backgroundColor);
    expect(finished).toBe(archived);
  });

  test('scrolls its head with the tiles', async () => {
    await page.viewport(1280, 640);
    const many = Array.from({ length: 12 }, (_, index) => named(`Project ${index}`));
    const screen = await mount(
      <WindowFrame>
        <div className="screen-stack">
          <DeskBody away={false} inView drawer={null} list={<WholeProjectList projects={many} />}>
            <p>The timeline</p>
          </DeskBody>
        </div>
      </WindowFrame>,
    );
    const head = screen.getByTestId('projects.head');
    expect(screen.getByTestId('projects.tab').elements()).toHaveLength(12);
    const before = boxOf(head).y;
    screen.getByTestId('shell.side').css('.scroll-view').element().scrollTop = 100;
    await expect.poll(() => boxOf(head).y).toBeCloseTo(before - 100, 0);
  });
});

describe('The project list’s group', () => {
  const both = [named('Camping'), named('Orchard', { member: false })];

  test('opens by itself while the project on screen is in it, and falls back when it leaves', async () => {
    const { others, toggle, tab } = await listOf(both, '/projects/orchard');
    await expect.element(toggle).toHaveAttribute('aria-expanded', 'true');
    await expect.element(others.getByTestId('projects.tab')).toHaveAttribute('aria-current', 'page');

    await tab('Camping').click();
    await expect.element(toggle).toHaveAttribute('aria-expanded', 'false');

    // Opened by the person, it stays open whatever is on screen.
    await toggle.click();
    await tab('Orchard').click();
    await expect.element(tab('Orchard')).toHaveAttribute('aria-current', 'page');
    await tab('Camping').click();
    await expect.element(tab('Camping')).toHaveAttribute('aria-current', 'page');
    await expect.element(toggle).toHaveAttribute('aria-expanded', 'true');
  });

  test('closed while its project is on screen, stays closed until another project comes on screen', async () => {
    const { others, toggle, names, tab, back } = await listOf(both, '/projects/orchard');
    await toggle.click();
    await expect.element(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(names(others)).toEqual([]);

    await tab('Camping').click();
    await expect.element(tab('Camping')).toHaveAttribute('aria-current', 'page');
    await expect.element(toggle).toHaveAttribute('aria-expanded', 'false');
    await back.click();
    await expect.element(toggle).toHaveAttribute('aria-expanded', 'true');
    await expect.element(tab('Orchard')).toHaveAttribute('aria-current', 'page');
  });
});

describe('The project list’s find field', () => {
  test('filters every group on the name as one types, a group with a match open while it has text, Finished out of its reach; one muted line where none matches; Esc clears it', async () => {
    const { find, none, mine, others, toggle, foot, names, tab } = await listOf(
      [
        named('Harbour lights'),
        named('Harbour draft', { state: 'draft', status: null }),
        named('Untitled', { name: null, state: 'draft', status: null }),
        named('Harbour wall', { member: false }),
        named('Harbour done', { state: 'finished', status: null, finished_at: '2026-10-20T09:00:00Z' }),
        named('Regatta', { state: 'finished', status: null, finished_at: '2026-10-20T09:00:00Z' }),
      ],
      '/projects/harbour-lights',
    );
    await expect.element(find).toHaveAttribute('placeholder', 'Find a project');
    await expect.element(find).toHaveAccessibleName('Find a project');
    expect(names(mine)).toEqual(['Harbour lights', 'Harbour draft', 'New project']);
    // Closed while the project on screen is not in it.
    await expect.element(toggle).toHaveAttribute('aria-expanded', 'false');

    // As it is typed, in any case: the group with a match stands open, the finished project is not
    // the field's to find, and Finished keeps its count.
    await userEvent.type(find, 'HARBOUR');
    await expect.element(find).toHaveValue('HARBOUR');
    expect(names(mine)).toEqual(['Harbour lights', 'Harbour draft']);
    await expect.element(toggle).toHaveAttribute('aria-expanded', 'true');
    expect(names(others)).toEqual(['Harbour wall']);
    expect(tab('Harbour done').query()).toBeNull();
    await expect.element(foot.getByTestId('projects.row.finished')).toHaveTextContent('Finished2');
    expect(none.query()).toBeNull();

    // A draft with no name yet is found by the name its tab shows; a group with no match goes.
    await find.fill('new proj');
    expect(names(mine)).toEqual(['New project']);

    await find.fill('harbour draft');
    expect(names(mine)).toEqual(['Harbour draft']);
    expect(others.query()).toBeNull();

    // With no text the list stands as it did, the group closed again.
    await find.fill('');
    expect(names(mine)).toEqual(['Harbour lights', 'Harbour draft', 'New project']);
    await expect.element(toggle).toHaveAttribute('aria-expanded', 'false');

    await find.fill('Harbour done');
    expect(names(mine)).toEqual([]);
    await expect.element(none).toHaveTextContent('No project matches “Harbour done”');
    expect(getComputedStyle(none.element()).color).toBe(cssColour('hsl(var(--muted-foreground))'));
    // The rows at the list's foot stand under it.
    expect(foot.getByRole('button').elements()).toHaveLength(2);

    await userEvent.keyboard('{Escape}');
    await expect.element(find).toHaveValue('');
    await expect.element(find).toHaveFocus();
    expect(none.query()).toBeNull();
    expect(names(mine)).toEqual(['Harbour lights', 'Harbour draft', 'New project']);
  });
});
