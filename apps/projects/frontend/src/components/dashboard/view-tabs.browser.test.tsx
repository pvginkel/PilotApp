/**
 * The dashboard's view tabs (view-tabs.tsx, use-view-tabs.ts; F161.2, F28.8), drawn as the screen has
 * them, over the new tab's panel, which opens a view in the tab at hand: a press on copy-plus, on a
 * tab, on its cross and on Close all, what shows then and the entries it leaves in the history; and
 * the tab at hand in sight on a line that is too short. That a tab's view, its toolbar and its scroll
 * come with it, and come back after a reload, is tests/dashboard/tabs.spec.ts's, and Back into a tab
 * tests/dashboard/history.spec.ts's.
 */

import type { ComponentProps } from 'react';
import { useRouter, useRouterState } from '@tanstack/react-router';
import { expect, test, vi } from 'vitest';
import { LineTab, LoneTab, NewViewButton, TabLine } from '@/components/dashboard/view-tabs';
import { NewViewPanel } from '@/components/dashboard/views-panel';
import { SCRATCH, useViewTabMoves, useViewTabs, type ViewTab } from '@/hooks/use-view-tabs';
import { stateOf } from '@/lib/dashboard/queries';
import { readState } from '@/lib/dashboard/state';
import { faceOf } from '@/lib/dashboard/tab-face';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { InDash } from '@/testing/dash';
import { DIMENSIONS, savedView, TIME, WORDS } from '@/testing/dashboard';
import { mount } from '@/testing/mount';

const VIEWS = [
  savedView('Conversations', 't=all&by=conversation&m=cost.sum&col=none', { system: true }),
  savedView('Where the week went', 't=qw&by=project&p=time,qweek&m=cost.sum&col=source', { system: true }),
];

const faceIn = (tab: ViewTab) => faceOf(tab, tab.now === null ? null : readState(tab.now), { dimensions: DIMENSIONS, views: VIEWS, label: (_, value) => value ?? '' });

const FacedTab = (props: ComponentProps<ComponentProps<typeof TabLine>['Tab']>) => <LineTab {...props} face={faceIn(props.tab)} />;

/** The screen's tabs: from two views on the line of them, with one its own at the toolbar's left; a tab with no view on the panel. */
function Views() {
  const { tabs, at } = useViewTabs();
  const moves = useViewTabMoves();
  const { history } = useRouter();
  const address = useRouterState({ select: (state) => state.location.href });
  return (
    <InDash>
      {/* A line of tabs of the project's behind the dashboard, which is on the page too. */}
      <div role="tablist">
        <button type="button" role="tab" aria-selected>
          Chat
        </button>
      </div>
      {at !== null && (
        <>
          {tabs.length > 1 && <TabLine tabs={tabs} at={at} moves={moves} Tab={FacedTab} />}
          {at.now === null ? (
            <NewViewPanel
              views={VIEWS}
              starred={[]}
              words={{ ...WORDS, time: TIME }}
              onOpen={(view) => moves.openView(at.id, view && { id: view.id, name: view.name }, view === null ? SCRATCH : stateOf(view.address))}
              onStar={vi.fn()}
              renamePending={false}
              onRename={vi.fn()}
              removePending={false}
              onRemove={vi.fn()}
            />
          ) : (
            tabs.length === 1 && (
              <div className="dash-bar">
                <LoneTab tab={at} face={faceIn(at)} onClose={() => moves.close(at.id)} />
                <NewViewButton moves={moves} />
              </div>
            )
          )}
        </>
      )}
      <button type="button" onClick={moves.closeAll}>
        Start over
      </button>
      <pre data-testid="entry">{JSON.stringify({ at: address, entries: history.length })}</pre>
    </InDash>
  );
}

test('a new tab’s id is none that the address bar would take for an address that Chat or the dashboard had once, `#chat/…` and `#dash/…`', async () => {
  const screen = await mount(<Views />, { at: '/projects/camping#dash' });
  /** What the page draws for an id to be `id`, its four characters the first after the point in base 36. */
  const drawnFor = (id: string) => parseInt(id, 36) / 36 ** 4;
  const draws = vi.spyOn(Math, 'random');
  for (const id of ['chat', 'dash', 'tent']) draws.mockReturnValueOnce(drawnFor(id));
  await screen.getByRole('button', { name: 'Start over' }).click();
  await expect.element(screen.getByTestId('entry')).toMatchTextContent('/projects/camping#dash/tent"');
});

test('copy-plus opens another on the panel, the line showing, each tab its icon and its name; the tab showing closed gives way to the one that showed before it; Close all leaves the panel', async () => {
  const screen = await mount(<Views />, { at: '/projects/camping#dash' });
  await screen.getByRole('button', { name: 'Start over' }).click();
  const [line, lone, panel, copyPlus] = [screen.getByTestId('dashboard.tabs'), screen.getByTestId('dashboard.tab'), screen.getByTestId('dashboard.panel'), screen.getByTestId('dashboard.new')];
  const names = () => textsOf(screen.getByTestId('dashboard.tabs.tab.name'));
  const lineTab = (name: string) => screen.getByTestId('dashboard.tabs.tab').filter({ hasText: name });
  const tab = (name: string) => lineTab(name).getByRole('tab');
  const open = (name: string) => screen.getByTestId('dashboard.panel.view.open').filter({ hasText: name }).click();
  /** The history once it stands at the tab at hand, whose id is in its address. */
  const entries = async (state: string) => {
    const entry = () => JSON.parse(screen.getByTestId('entry').element().textContent!) as { at: string; entries: number };
    await expect.poll(() => entry().at).toMatch(new RegExp(`^/projects/camping#dash/[a-z0-9]{4}${state}$`));
    return entry().entries;
  };
  await expect.element(panel).toBeVisible();
  await screen.getByTestId('dashboard.panel.scratch').click();
  await expect.element(lone).toHaveTextContent('Project');

  await copyPlus.click();
  expect(names()).toEqual(['Project', 'New view']);
  await expect.element(tab('New view')).toHaveAttribute('aria-selected', 'true');
  await expect.element(lineTab('New view').css('svg.lucide-layout-list')).toBeVisible();
  await expect.element(panel).toBeVisible();
  await expect.element(lone).not.toBeInTheDocument();
  await expect.element(screen.getByTestId('dashboard.tabs.close-all')).toBeVisible();
  expect(line.element().lastElementChild).toBe(copyPlus.element());

  await open('Where the week went');
  expect(names()).toEqual(['Project', 'Where the week went']);
  await expect.element(lineTab('Where the week went').css('svg.lucide-chart-line')).toBeVisible();
  await expect.element(lone).not.toBeInTheDocument();
  await copyPlus.click();
  await open('Conversations');
  expect(names()).toEqual(['Project', 'Where the week went', 'Conversations']);

  await tab('Project').click();
  await expect.element(tab('Project')).toHaveAttribute('aria-selected', 'true');
  await tab('Conversations').click();
  await expect.element(tab('Conversations')).toHaveAttribute('aria-selected', 'true');
  const before = await entries('/t=all&by=conversation&m=cost.sum&col=none');
  await lineTab('Conversations').getByTestId('dashboard.tabs.tab.close').click();
  expect(names()).toEqual(['Project', 'Where the week went']);
  await expect.element(tab('Project')).toHaveAttribute('aria-selected', 'true');
  await expect.element(tab('Project')).toHaveFocus();

  await lineTab('Where the week went').click({ button: 'middle' });
  await expect.element(line).not.toBeInTheDocument();
  await expect.element(lone).toHaveTextContent('Project');
  expect(await entries(`/${SCRATCH}`)).toBe(before);

  await copyPlus.click();
  expect(names()).toEqual(['Project', 'New view']);
  await screen.getByTestId('dashboard.tabs.close-all').click();
  await expect.element(line).not.toBeInTheDocument();
  await expect.element(lone).not.toBeInTheDocument();
  await expect.element(panel).toBeVisible();
  expect(await entries('')).toBe(before + 1);
});

test('the tab at hand is brought into the line where the tabs do not fit, also one that came to hand in a page that is hidden, as that is shown', async () => {
  const tabs = Array.from({ length: 30 }, (_, view): ViewTab => ({ id: `v${view}`, view: null, opened: SCRATCH, now: SCRATCH, sorts: {}, scroll: { main: 0, drawer: 0, table: { top: 0, left: 0 } } }));
  const line = (at: number) => (
    <InDash>
      <TabLine tabs={tabs} at={tabs[at]} moves={{ show: vi.fn(), open: vi.fn(), close: vi.fn(), closeAll: vi.fn() }} Tab={FacedTab} />
    </InDash>
  );
  const screen = await mount(line(0));
  const row = screen.css('.doc-tabs-row');
  /** How far the middle of the tab at hand stands from the line's. */
  const offMiddle = () => {
    const [on, box] = [boxOf(screen.css('.dtab.on')), boxOf(row)];
    return on.left + on.width / 2 - (box.left + box.width / 2);
  };
  await expect.element(row).toBeVisible();
  expect(row.element().scrollLeft).toBe(0);
  await screen.rerender(line(15));
  expect(offMiddle()).toBeCloseTo(0, 0);

  await hidePage();
  await screen.rerender(line(3));
  await screen.rerender(line(25));
  await showPage();
  expect(offMiddle()).toBeCloseTo(0, 0);

  // Come to hand and gone again, in sight as it stands.
  const stood = row.element().scrollLeft;
  await hidePage();
  await screen.rerender(line(3));
  await screen.rerender(line(24));
  await showPage();
  expect(row.element().scrollLeft).toBe(stood);
});
