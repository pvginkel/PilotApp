/**
 * Finished's and Archived's find field (F128.2), each view's own: "Find a project", which filters the
 * view's projects on the name as one types, one muted line where none matches, Esc clearing it, the focus
 * staying in it. Where the field stands is list-grid.browser.test.tsx's; that each row at the list's foot
 * opens its view, on the projects the server has in it, tests/projects/list-views.spec.ts's and
 * project-list.spec.ts's.
 */

import { expect, test } from 'vitest';
import { userEvent } from 'vitest/browser';
import { FoundProjects } from '@/components/projects/project-column';
import { textsOf } from 'pilot-ui/testing/boxes';
import { cssColour } from 'pilot-ui/testing/colours';
import { mount } from '@/testing/mount';
import { Column, projectTab, Tile } from '@/testing/project-list';

for (const { view, name, ended } of [
  { view: 'finished', name: 'Finished', ended: { state: 'finished', status: null, finished_at: '2026-10-20T09:00:00Z' } },
  { view: 'archived', name: 'Archived', ended: {} },
] as const) {
  test(`${name}’s find field filters its projects on the name as one types, one muted line where none matches, Esc clearing it`, async () => {
    const projects = ['Harbour', 'Beacon'].map((each) => projectTab({ id: each, address: each.toLowerCase(), name: each, ...ended }));
    const screen = await mount(
      <Column width={300}>
        <FoundProjects view={view} projects={projects} tile={(project) => <Tile project={project} archived={view === 'archived'} />} />
      </Column>,
    );
    const [find, none] = [screen.getByTestId(`projects.${view}.find`), screen.getByTestId(`projects.${view}.none`)];
    const names = () => textsOf(screen.getByTestId('projects.tab.name'));
    await expect.element(find).toHaveAttribute('placeholder', 'Find a project');
    await expect.element(find).toHaveAccessibleName('Find a project');
    expect(names()).toEqual(['Harbour', 'Beacon']);
    expect(none.query()).toBeNull();

    // As it is typed, in any case.
    await userEvent.type(find, 'HARB');
    await expect.element(find).toHaveValue('HARB');
    expect(names()).toEqual(['Harbour']);
    await find.fill('');
    expect(names()).toEqual(['Harbour', 'Beacon']);

    // A project that is not the view's is not its to find.
    await find.fill('Lighthouse');
    expect(names()).toEqual([]);
    await expect.element(none).toHaveTextContent('No project matches “Lighthouse”');
    expect(getComputedStyle(none.element()).color).toBe(cssColour('hsl(var(--muted-foreground))'));

    await userEvent.keyboard('{Escape}');
    await expect.element(find).toHaveValue('');
    expect(none.query()).toBeNull();
    expect(names()).toEqual(['Harbour', 'Beacon']);
    await expect.element(find).toHaveFocus();
  });
}
