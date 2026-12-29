/**
 * The quick filters (F162.6): a line under the chips, each with its count and the cost of what it
 * keeps in the view's scope, a task's answer; a press turns one on, filtering or marking as it was
 * made, with no chip added, a second press off, each a new entry (F160.4); one that is on narrows the
 * others' counts. "Add as quick filter", in a dimension's pane and in that of a threshold on each item,
 * makes one under a name, for everyone, its amount the cost, no chip joining the scope; its × removes it
 * after a dialog. How the line stands, one that counts nothing and is off taking no press, and what the
 * name asks is src/components/dashboard/quick-filters.browser.test.tsx's. A count whose answer the stream
 * lost, as it dropped or before it first stood, is asked again as it comes up (F160.6); the counts are
 * asked again where their answer lacks a quick filter another person made since they were read. That the
 * walk's event reads them again with the rows is `walk-reads.spec.ts`'s. The figures are the tally's
 * (`backend/tests/dashboard/test_tally.py`), on projects of the spec's own; the quick filters are
 * everyone's in the worker's record, so each is found by its name.
 */

import type { Page, Request } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import type { Collection } from '../support/collection';
import { makeUnique } from '../support/helpers';
import { dashboardAddress, type DashboardPage } from '../support/page-objects/dashboard-page';
import type { People } from '../support/people';
import { projectAddress, type Projects } from '../support/projects';

/** The words of the quick filters a spec makes, so that the record is left without them. */
const MADE = 'Spec chats';

/** The tally loaded on two projects of the person's, beside two more of theirs under the chip that names all four: `more()` loads it on those two. */
async function tally(people: People, projects: Projects, collection: Collection) {
  const me = await people.signIn();
  const ids: string[] = [];
  for (const name of ['Recipes', 'Bikes', 'Pantry', 'Rides']) ids.push(await projects.make({ name: makeUnique(name), members: [me.handle!] }));
  await collection.loadScenario('tally', { 'recipe-box': ids[0], 'bike-log': ids[1] });
  return {
    first: ids[0],
    chip: `c=project:${[...ids].sort().join(',')}`,
    more: () => collection.loadScenario('tally', { 'recipe-box': ids[2], 'bike-log': ids[3] }),
  };
}

const toast = (page: Page) => page.getByTestId('app-shell.toast.item');

const historyLength = (page: Page) => page.evaluate(() => history.length);

/** The state the address names, its tab's id read off. */
const stateOf = (page: Page) => decodeURIComponent(new URL(page.url()).hash.replace(/^#dash\/[^/=]+\//, ''));

const isMade = (request: Request) => request.method() === 'POST' && new URL(request.url()).pathname === '/api/projects/ui/dashboard/quick-filters';

/** The seeded quick filters' counts and amounts by Call over the tally, as `test_tally.py` pins them. */
async function expectSeeded(dashboard: DashboardPage) {
  const expected: [string, string, string | null][] = [
    ['Waits past the cache TTL', '1', '$0.24'],
    ['Cache misses', '2', '$0.49'],
    ['Compactions', '1', null],
    ['Outlier rows', '1', null],
    ['Expensive calls', '1', '$1.05'],
  ];
  for (const [label, count, amount] of expected) {
    const quickFilter = dashboard.quickFilter(label);
    await expect(quickFilter.count).toHaveText(count);
    if (amount === null) await expect(quickFilter.amount).toHaveCount(0);
    else await expect(quickFilter.amount).toHaveText(amount);
  }
}

test.describe('The quick filters', () => {
  test.afterEach(async ({ page, backendUrl }) => {
    const response = await page.request.get(`${backendUrl}/api/projects/ui/dashboard/catalogue?part=stored`);
    const { quick_filters } = (await response.json()) as { quick_filters: { id: string; label: string }[] };
    for (const made of quick_filters.filter((each) => each.label.startsWith(MADE))) {
      const removed = await page.request.delete(`${backendUrl}/api/projects/ui/dashboard/quick-filters/${made.id}`);
      expect(removed.status(), await removed.text()).toBe(204);
    }
  });

  test('a press turns one on, filtering as it was made with no chip added, narrowing the others’ counts; a second press turns it off, each a new entry', { tag: '@wire' }, async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    const { first, chip } = await tally(people, projects, collection);
    await shell.open(`${projectAddress(first)}${dashboardAddress(`t=all&by=call&m=cost.sum&${chip}`)}`);
    await expectSeeded(dashboard);
    const entries = await historyLength(page);
    const pastTtl = dashboard.quickFilter('Waits past the cache TTL');

    await pastTtl.toggle.click();

    expect(stateOf(page)).toContain('&b=past_ttl&');
    await expect(pastTtl.toggle).toHaveAttribute('aria-pressed', 'true');
    await expect(pastTtl.item).toHaveClass(/\bon\b/);
    await expect(dashboard.rows).toHaveCount(1);
    await expect(dashboard.allValues).toHaveText(['$0.24']);
    await expect(dashboard.chips).toHaveCount(1);
    await expect(dashboard.quickFilter('Cache misses').count).toHaveText('1');
    await expect(dashboard.quickFilter('Cache misses').amount).toHaveText('$0.24');
    await expect(dashboard.quickFilter('Compactions').count).toHaveText('0');
    await expect(dashboard.quickFilter('Compactions').toggle).toHaveAttribute('aria-disabled', 'true');
    await expect(dashboard.quickFilter('Expensive calls').amount).toHaveText('$0.00');
    await expect(pastTtl.toggle).not.toHaveAttribute('aria-disabled');
    expect(await historyLength(page)).toBe(entries + 1);

    await pastTtl.toggle.click();

    expect(stateOf(page)).not.toContain('b=');
    await expect(pastTtl.toggle).toHaveAttribute('aria-pressed', 'false');
    await expect(dashboard.rows).toHaveCount(16);
    await expectSeeded(dashboard);
    expect(await historyLength(page)).toBe(entries + 2);
  });

  test('“Add as quick filter” in a dimension’s pane makes one of its chip under a name, for everyone, its amount the cost, with no chip added; it marks as it was made, and its × removes it after a dialog; a threshold’s pane on each item makes one too', { tag: '@wire' }, async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    const { first, chip } = await tally(people, projects, collection);
    await shell.open(`${projectAddress(first)}${dashboardAddress(`t=all&by=call&m=cost.sum&${chip}`)}`);
    await expectSeeded(dashboard);
    const before = stateOf(page);
    const entries = await historyLength(page);

    await dashboard.addFilter.click();
    await dashboard.filterGroup('Attributes').getByText('Source', { exact: true }).click();
    await dashboard.paneValue("Pilot's chats").getByRole('checkbox').check();
    await dashboard.paneMark.click();
    await dashboard.paneQuickFilter.click();
    const name = makeUnique(MADE);
    await dashboard.quickFilterName.fill(name);
    const made = page.waitForRequest(isMade);
    await dashboard.quickFilterSave.click();

    expect((await made).postDataJSON()).toEqual({ label: name, chip: '~source:chat', amount: 'cost' });
    await expect(dashboard.pane).toHaveCount(0);
    await expect(toast(page)).toContainText(`Added the quick filter "${name}" for everyone`);
    const chats = dashboard.quickFilter(name);
    await expect(chats.count).toHaveText('3');
    await expect(chats.amount).toHaveText('$0.25');
    await expect(chats.toggle.getByLabel('Marks')).toHaveCount(1);
    await expect(dashboard.chips).toHaveCount(1);
    expect(stateOf(page)).toBe(before);
    expect(await historyLength(page)).toBe(entries);

    await chats.toggle.click();

    expect(stateOf(page)).toMatch(/&b=[^&]+&/);
    await expect(dashboard.rows).toHaveCount(16);
    await expect(page.locator('[data-testid="dashboard.row"].marked')).toHaveCount(3);

    await chats.item.hover();
    await chats.remove.click();
    await expect(dashboard.quickFilterRemoveDialog.getByTestId('dashboard.quick-filter.remove-dialog.title')).toHaveText(`Remove the quick filter "${name}"?`);
    await dashboard.quickFilterRemoveDialog.getByTestId('dashboard.quick-filter.remove-dialog.confirm').click();

    await expect(dashboard.quickFilterRemoveDialog).toHaveCount(0);
    await expect(toast(page).last()).toContainText(`Removed the quick filter "${name}" for everyone`);
    await expect(chats.item).toHaveCount(0);
    await expect(page.locator('[data-testid="dashboard.row"].marked')).toHaveCount(0);
    await expectSeeded(dashboard);

    await dashboard.go(dashboardAddress(`t=all&by=project&m=cost.sum&${chip}&c=!@items,gt,1,cost.sum`));
    await expect(dashboard.allValues).toHaveText(['$1.23']);
    await dashboard.chipWords(dashboard.chips.last()).click();
    await dashboard.thresholdQuickFilter.click();
    await expect(dashboard.quickFilterName).toHaveValue('Each call not: Cost > 1');
    const cheap = makeUnique(`${MADE} cheap`);
    await dashboard.quickFilterName.fill(cheap);
    const kept = page.waitForRequest(isMade);
    await dashboard.quickFilterSave.click();

    expect((await kept).postDataJSON()).toEqual({ label: cheap, chip: '!@items,gt,1,cost.sum', amount: 'cost' });
    await expect(dashboard.threshold).toHaveCount(0);
    await expect(dashboard.quickFilter(cheap).count).toHaveText('15');
    await expect(dashboard.quickFilter(cheap).amount).toHaveText('$1.23');
  });

  test('are everyone’s: one another person made meanwhile shows as the line shows again, its count asked again', { tag: '@cache' }, async ({ page, backendUrl, people, projects, collection, shell, dashboard }) => {
    const { first, chip } = await tally(people, projects, collection);
    await shell.open(`${projectAddress(first)}${dashboardAddress(`t=all&by=call&m=cost.sum&${chip}`)}`);
    await expectSeeded(dashboard);
    await dashboard.newView.click();
    // The new tab's own read of the stored filters settles before the POST: one in flight across it would be shared, by the first tab's line, as its answer after the click.
    const scratchRead = page.waitForResponse((answer) => new URL(answer.url()).searchParams.get('part') === 'stored');
    await dashboard.scratch.click();
    await expect(dashboard.lineTabs).toHaveCount(2);
    await scratchRead;
    const name = makeUnique(MADE);
    const response = await page.request.post(`${backendUrl}/api/projects/ui/dashboard/quick-filters`, { data: { label: name, chip: 'source:chat', amount: 'cost' } });
    expect(response.status(), await response.text()).toBe(201);
    const stored = page.waitForResponse((answer) => new URL(answer.url()).searchParams.get('part') === 'stored');

    await dashboard.lineTabs.first().click();

    await stored;
    await expect(dashboard.quickFilter(name).item).toHaveCount(1);
    // The counts were read before it was made: their answer lacks it, so the line asks them again.
    await expect(dashboard.quickFilter(name).count).toHaveText('3');
    await expect(dashboard.quickFilter(name).amount).toHaveText('$0.25');
    await expect(dashboard.panel).toHaveCount(0);
  });

  test('asks a count again as the stream comes back up where its answer came while the stream was down', { tag: '@live' }, async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
    deploymentSse,
    outage,
  }) => {
    const { first, chip } = await tally(people, projects, collection);
    await shell.open(`${projectAddress(first)}${dashboardAddress(`t=all&by=call&m=cost.sum&${chip}`)}`);
    await deploymentSse.ensureConnected();
    await expectSeeded(dashboard);
    await outage.drop();
    const counts = dashboard.countsReads();
    const started = page.waitForResponse((response) => new URL(response.url()).pathname === '/api/projects/ui/dashboard/counts/quick-filters');

    await dashboard.quickFilter('Waits past the cache TTL').toggle.click();
    await started;
    await expect(dashboard.rows).toHaveCount(1);
    await expect(dashboard.quickFilters).toHaveAttribute('aria-busy', 'true');

    await outage.end();

    await expect(dashboard.quickFilter('Cache misses').count).toHaveText('1');
    await expect(dashboard.quickFilters).toHaveAttribute('aria-busy', 'false');
    expect(counts()).toHaveLength(2);
    expect(counts()[1]).toBe(counts()[0]);
  });

  test('reads the counts as the stream first stands where the dashboard opened with none, their answer then lost', { tag: '@live' }, async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
    deploymentSse,
    outage,
  }) => {
    const { first, chip } = await tally(people, projects, collection);
    await outage.refuse();
    const started = page.waitForResponse((response) => new URL(response.url()).pathname === '/api/projects/ui/dashboard/counts/quick-filters');

    await shell.open(`${projectAddress(first)}${dashboardAddress(`t=all&by=call&m=cost.sum&${chip}`)}`);
    await expect(dashboard.rows).toHaveCount(16);
    await started;
    await expect(dashboard.quickFilter('Cache misses').count).toHaveText('–');

    await outage.end();
    await deploymentSse.ensureConnected();

    await expectSeeded(dashboard);
  });
});
