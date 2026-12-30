/**
 * An adopted project (F152.8, F128.2): the project Pilot makes for a group of work done before it,
 * archived from its birth and never brought back. Its row among the archived projects reads "Adopted"
 * where an archived project has its status, and its head, off a phone and on one, has no menu. That it
 * is listed with the archived projects, and in that state, is the backend's
 * (tests/api/projects/test_projects_list.py); that a row of theirs opens its project,
 * tests/projects/project-list.spec.ts's and, on a phone, phone-home.spec.ts's.
 */

import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { FoundProjects } from '@/components/projects/project-column';
import { textsOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { projectHead } from '@/testing/project';
import { WholePhoneHead, WholeProjectHead } from '@/testing/project-head';
import { Column, projectTab, Tile } from '@/testing/project-list';

/** Its name, as Pilot gives it. */
const NAME = 'Bike log: the first rides';

const SCREENS = [
  { on: 'a desk', width: 1280, height: 720 },
  { on: 'a phone', width: 390, height: 844 },
];

test.each(SCREENS)('An adopted project’s row in the Archived view reads “Adopted” on $on', async ({ width, height }) => {
  await page.viewport(width, height);
  const adopted = projectTab({ id: 'adopted', address: 'draft-7', name: NAME, state: 'adopted', status: null, member: false });
  const screen = await mount(
    <Column>
      <FoundProjects view="archived" projects={[projectTab(), adopted]} tile={(project) => <Tile key={project.id} project={project} archived />} />
    </Column>,
  );
  expect(textsOf(screen.getByTestId('projects.tab.name'))).toEqual(['Camping', NAME]);
  expect(textsOf(screen.getByTestId('projects.tab.status'))).toEqual(['Not started', 'Adopted']);
});

test.each(SCREENS)('An adopted project’s head has its name, the Archived chip and no menu on $on, an archived one’s its menu', async ({ on, width, height }) => {
  await page.viewport(width, height);
  const head = (state: 'open' | 'adopted') => {
    const project = projectHead({ name: NAME, state, archived: true, member: false });
    return on === 'a phone' ? <WholePhoneHead project={project} /> : <WholeProjectHead project={project} width={560} />;
  };
  const screen = await mount(head('adopted'));
  await expect.element(screen.getByTestId('project.name')).toHaveTextContent(NAME);
  await expect.element(screen.getByTestId('project.archived')).toHaveTextContent('Archived');
  await expect.element(screen.getByTestId('project.archived')).toBeVisible();
  const menu = screen.getByTestId('project.menu.button');
  expect(menu.query()).toBeNull();

  await screen.rerender(head('open'));
  await expect.element(menu).toBeVisible();
});
