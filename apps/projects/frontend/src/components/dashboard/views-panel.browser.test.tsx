/**
 * The new tab's panel (views-panel.tsx; F161.4) on the views and the stars it is given: its block
 * centred, what a row says and offers, the find over both lists, the starred first, a rename's field,
 * and the line under the heading of a list that is scrolled. That the views and the words are the
 * server's, and that a star, a rename and a remove reach the view pressed and stand after a reload,
 * is tests/dashboard/tabs.spec.ts's.
 */

import type { ComponentProps } from 'react';
import { describe, expect, test, vi } from 'vitest';
import { userEvent } from 'vitest/browser';
import { NewViewPanel } from '@/components/dashboard/views-panel';
import type { SavedView } from '@/lib/dashboard/queries';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { InDash } from '@/testing/dash';
import { savedView, TIME, WORDS } from '@/testing/dashboard';
import { mount } from '@/testing/mount';

const PROJECTS = savedView('Projects', 't=all&by=project&m=cost.sum&m=calls.count&col=source', { system: true, note: 'Each project’s cost and calls, over all time, colored by source' });
const CONVERSATIONS = savedView('Conversations', 't=all&by=conversation&m=cost.sum&col=none', { system: true });
const WEEK = savedView('Where the week went', 't=qw&by=project&p=time,qweek&m=cost.sum&col=source', { system: true });
const SYSTEM = [PROJECTS, CONVERSATIONS, WEEK];
const ALPHA = savedView('Rides alpha', 't=all&by=project&m=cost.sum&col=none');
const BETA = savedView('Rides beta', 't=all&by=source&m=cost.sum&col=none');
const CALLS = savedView('Calls by source', 't=d7&by=source&p=table&m=calls.count&col=none');

type Panel = ComponentProps<typeof NewViewPanel>;

/** The panel on the system's views and `saved`, by its parts, and the same drawn again on what the test gives. */
async function panelOf(saved: SavedView[], over: Partial<Panel> = {}) {
  const drawn = (now: Partial<Panel>) => (
    <InDash>
      <NewViewPanel
        views={[...SYSTEM, ...saved]}
        starred={[]}
        words={{ ...WORDS, time: TIME }}
        onOpen={vi.fn()}
        onStar={vi.fn()}
        renamePending={false}
        onRename={vi.fn()}
        removePending={false}
        onRemove={vi.fn()}
        {...over}
        {...now}
      />
    </InDash>
  );
  const screen = await mount(drawn({}));
  const listed = (testId: string) => {
    const list = screen.getByTestId(testId);
    return {
      list,
      names: () => textsOf(list.getByTestId('dashboard.panel.view.name')),
      row: ({ id }: SavedView) => {
        const row = list.css(`[data-view="${id}"]`);
        return { row, open: row.getByTestId('dashboard.panel.view.open'), act: (act: string) => row.getByTestId(`dashboard.panel.view.${act}`) };
      },
    };
  };
  return {
    screen,
    panel: screen.getByTestId('dashboard.panel'),
    find: screen.getByTestId('dashboard.panel.find'),
    system: listed('dashboard.panel.system'),
    saved: listed('dashboard.panel.saved'),
    redraw: (now: Partial<Panel>) => screen.rerender(drawn(now)),
  };
}

test('the panel’s block is centred, the find and Start from scratch over System views at the left and Saved views at the right', async () => {
  const { screen, panel, find, system, saved } = await panelOf([ALPHA]);
  await expect.element(find).toHaveAttribute('placeholder', 'Find a view');
  const scratch = screen.getByTestId('dashboard.panel.scratch');
  await expect.element(scratch).toHaveTextContent('Start from scratch');
  await expect.element(scratch).toHaveAttribute('title', 'This quota week, by project, cost alone');
  await expect.element(system.list.getByRole('heading')).toHaveTextContent('System views');
  await expect.element(saved.list.getByRole('heading')).toHaveTextContent('Saved views');
  expect(system.names()).toEqual(['Projects', 'Conversations', 'Where the week went']);
  expect(saved.names()).toEqual(['Rides alpha']);

  expect(boxOf(system.list).top).toBe(boxOf(saved.list).top);
  expect(boxOf(system.list).right).toBeLessThanOrEqual(boxOf(saved.list).left);
  const [around, head, lists] = [boxOf(panel), boxOf(screen.getByTestId('dashboard.panel.head')), boxOf(screen.getByTestId('dashboard.panel.lists'))];
  expect(head.top - around.top).toBeGreaterThan(50);
  expect(Math.abs(head.top - around.top - (around.bottom - lists.bottom))).toBeLessThanOrEqual(1);
});

describe('A view’s row', () => {
  test('has what the view draws and its note in its tooltip, and its presentation’s icon', async () => {
    const { system, saved } = await panelOf([CALLS]);
    await expect
      .element(system.row(PROJECTS).open)
      .toHaveAttribute('title', 'By Project · All time · Cost, Calls\nEach project’s cost and calls, over all time, colored by source');
    await expect.element(saved.row(CALLS).open).toHaveAttribute('title', 'Table by Source · Last 7 days · Calls');
    const icon = ({ row }: ReturnType<typeof system.row>) => row.element().querySelector('.dash-view > svg')!.classList;
    expect(icon(system.row(PROJECTS))).toContain('lucide-chart-bar');
    expect(icon(system.row(WEEK))).toContain('lucide-chart-line');
    expect(icon(saved.row(CALLS))).toContain('lucide-table');
  });

  for (const { of, view, acts } of [
    { of: 'a system view, its star alone', view: PROJECTS, acts: ['star'] },
    { of: 'a saved view, its rename, its remove and its star', view: CALLS, acts: ['rename', 'remove', 'star'] },
  ]) {
    test(`shows on hover, of ${of}`, async () => {
      const { system, saved } = await panelOf([CALLS]);
      const { row, act } = (view.system ? system : saved).row(view);
      for (const each of ['rename', 'remove', 'star']) expect(act(each).elements()).toHaveLength(acts.includes(each) ? 1 : 0);
      for (const each of acts) await expect.element(act(each)).toHaveStyle({ opacity: '0' });
      await row.hover();
      for (const each of acts) await expect.element(act(each)).toHaveStyle({ opacity: '1' });
    });
  }
});

test('the find leaves in both lists the views whose name has it, case aside, a list with none saying so, and Esc clears it', async () => {
  const { find, system, saved } = await panelOf([ALPHA, BETA, CALLS]);
  await find.fill('RIDES');
  expect(saved.names()).toEqual(['Rides alpha', 'Rides beta']);
  expect(system.names()).toEqual([]);
  await expect.element(system.list.getByTestId('dashboard.panel.system.none')).toHaveTextContent('No view matches.');

  await find.click();
  await userEvent.keyboard('{Escape}');
  await expect.element(find).toHaveValue('');
  expect(system.names()).toEqual(['Projects', 'Conversations', 'Where the week went']);
  expect(saved.names()).toEqual(['Rides alpha', 'Rides beta', 'Calls by source']);
});

test('each list has the starred first, in the order starred, its star pressed, and a press on a star asks the other', async () => {
  const onStar = vi.fn();
  const { system, saved, redraw } = await panelOf([ALPHA, BETA], { onStar });
  await saved.row(BETA).row.hover();
  await saved.row(BETA).act('star').click();
  await redraw({ starred: [BETA.id] });
  expect(saved.names()).toEqual(['Rides beta', 'Rides alpha']);
  await saved.row(ALPHA).row.hover();
  await saved.row(ALPHA).act('star').click();
  await redraw({ starred: [BETA.id, ALPHA.id] });
  expect(saved.names()).toEqual(['Rides beta', 'Rides alpha']);
  await expect.element(saved.row(ALPHA).act('star')).toHaveAttribute('aria-pressed', 'true');
  await saved.row(BETA).row.hover();
  await saved.row(BETA).act('star').click();
  await redraw({ starred: [ALPHA.id, WEEK.id] });
  expect(saved.names()).toEqual(['Rides alpha', 'Rides beta']);
  expect(system.names()).toEqual(['Where the week went', 'Projects', 'Conversations']);
  expect(onStar.mock.calls).toEqual([
    [BETA, true],
    [ALPHA, true],
    [BETA, false],
  ]);
});

test('a rename is typed in place, its field focused and holding the name; Esc leaves the name as it was', async () => {
  const onRename = vi.fn();
  const { saved } = await panelOf([ALPHA, BETA], { onRename });
  await saved.row(BETA).row.hover();
  await saved.row(BETA).act('rename').click();
  const field = saved.list.getByTestId('dashboard.panel.view.name-field');
  await expect.element(field).toHaveFocus();
  await expect.element(field).toHaveValue('Rides beta');
  await field.fill('Anything else');
  await userEvent.keyboard('{Escape}');
  await expect.element(field).not.toBeInTheDocument();
  expect(saved.names()).toEqual(['Rides alpha', 'Rides beta']);
  expect(onRename).not.toHaveBeenCalled();
});

test('a list scrolled from its top has a line under its heading, also in a page hidden and shown again, and one whose scroll’s event comes after the hiding', async () => {
  const { screen, saved, system } = await panelOf(Array.from({ length: 60 }, (_, ride) => savedView(`Ride ${ride + 1}`, 't=all&by=project&m=cost.sum&col=none')));
  await expect.element(saved.list).toBeVisible();
  const lists = screen.css('.dash-views-list');
  const list = lists.last().element();
  const lined = () => [system, saved].map((each) => each.list.element().classList.contains('scrolled'));
  expect(lined()).toEqual([false, false]);

  list.scrollTop = 50;
  await hidePage();
  await showPage();
  expect(list.scrollTop).toBe(50);
  await expect.poll(lined).toEqual([false, true]);

  list.scrollTop = 80;
  await hidePage();
  expect(lined()).toEqual([false, true]);
  await showPage();
  expect(lined()).toEqual([false, true]);

  list.scrollTop = 0;
  await expect.poll(lined).toEqual([false, false]);
});
