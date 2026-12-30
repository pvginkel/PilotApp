/**
 * A project's tight head off a phone (F2): its parts giving way in one order, the repo, the name down
 * to its floor, 250 px or its own width where that is less, the step's name down to its own, then the
 * members, folding to the first avatars and a count; then standing in its two rows, a tab open under
 * it or not, and in one again as its parts let it. The rest keeps its size, the step button no wider
 * than 350 px, each part clear of the next and the menu inside the head; and so in a page that is hidden
 * and shown again. Each head is as wide as the
 * app's is beside the project list and the side panel, in a window of the size told; that the page
 * leaves it what they do not take is src/components/panel/panel-divider-share.browser.test.tsx's, a
 * phone's head tight-phone-head.browser.test.tsx's.
 */

import type { ReactNode } from 'react';
import { NotebookText } from 'lucide-react';
import { beforeEach, describe, expect, onTestFinished, test } from 'vitest';
import { page, type Locator } from 'vitest/browser';
import { DocTabLine, TabFace } from '@/components/projects/doc-tabs';
import type { TabLine } from '@/hooks/use-doc-tabs';
import type { ProjectHead } from '@/hooks/use-projects';
import { linker } from '@/lib/links';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { mount } from '@/testing/mount';
import { newTabs } from '@/testing/new-tabs';
import { planNote, planTask } from '@/testing/plan';
import { projectHead } from '@/testing/project';
import { WholeProjectHead } from '@/testing/project-head';

type Member = ProjectHead['members'][number];

const LONG_STEP = planTask('a', 'in_progress', { title: 'A step whose title runs on well past what the head has room for' });
/** The step's name gives way down to this width (steps-button.tsx). */
const NAME_FLOOR = 28;
/** The project's name gives way in one row down to this width, where it is wider (project-head.tsx). */
const PROJECT_NAME_FLOOR = 250;

const member = (name: string, avatar_slot: number): Member => ({ handle: name.toLowerCase(), name: `${name} Example`, initials: `${name[0]}E`, avatar_slot });
/** Six people, in the order they joined. */
const SIX = ['Ada', 'Ben', 'Cleo', 'Dan', 'Eve', 'Finn'].map((name, index) => member(name, index + 1));

const cut = (locator: Locator) => locator.element().scrollWidth > locator.element().clientWidth;
const width = (locator: Locator) => boxOf(locator).width;

/** The head has measured itself and its members: their observers tell of it as a frame ends, and what they set is drawn before the next one's. */
const settled = () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));

/** The parts of a head of the project given, on a page `width` px wide, and what draws it anew. */
async function headOf(over: Partial<ProjectHead>, width: number, around: Parameters<typeof mount>[1] = {}, under?: ReactNode) {
  const drawn = (next: Partial<ProjectHead>, wide: number, below: ReactNode) => (
    <WholeProjectHead project={projectHead(next)} width={wide}>
      {below}
    </WholeProjectHead>
  );
  const screen = await mount(drawn(over, width, under), around);
  await settled();
  const members = screen.getByTestId('project.members');
  return {
    screen,
    root: screen.getByTestId('project.head'),
    name: screen.getByTestId('project.name'),
    ticket: screen.getByTestId('project.ticket'),
    repo: screen.getByTestId('project.repo'),
    draft: screen.getByTestId('project.draft'),
    archived: screen.getByTestId('project.archived'),
    finished: screen.getByTestId('project.finished'),
    autopilot: screen.getByTestId('project.autopilot'),
    step: screen.getByTestId('project.step'),
    stepName: screen.getByTestId('project.step.name'),
    ring: screen.getByTestId('project.step.ring'),
    members,
    avatars: members.css('.avatar:not([data-testid="project.members.more"])'),
    more: screen.getByTestId('project.members.more'),
    menuButton: screen.getByTestId('project.menu.button'),
    /** The head drawn anew: the project's fields over the first ones', its page's width, what stands under it. */
    async redraw({ now = {}, wide = width, below = under }: { now?: Partial<ProjectHead>; wide?: number; below?: ReactNode }) {
      await screen.rerender(drawn({ ...over, ...now }, wide, below));
      await settled();
    },
  };
}

type Head = Awaited<ReturnType<typeof headOf>>;

/** Whether the head stands in its two rows: the step below the name's row. */
const twoRows = ({ name, step }: Head): boolean => boxOf(step).top >= boxOf(name).bottom;

/**
 * Every part of the head that shows, left to right in its row, each clear of the next and inside the
 * head, which is as wide as its page; in one row the step's anchor is its button's width, no blank
 * standing beside it; in either the step's button no wider than 350 px.
 */
function clear({ root }: Head): void {
  const head = root.element();
  const edge = head.getBoundingClientRect().right;
  const parts = [...head.querySelectorAll(':scope > .head-row > *, .members > *, .step-anchor > .btn')]
    .filter((part) => !['step-anchor', 'members', 'grow'].some((name) => part.classList.contains(name)))
    .map((part) => part.getBoundingClientRect())
    .filter((box) => box.width > 0);
  expect(parts.length).toBeGreaterThan(3);
  for (const [index, part] of parts.slice(1).entries()) {
    // A part below the one before it starts the second row.
    if (part.top >= parts[index].bottom) continue;
    // The avatars overlap by 2px on purpose.
    expect(part.left).toBeGreaterThanOrEqual(parts[index].right - 2.01);
  }
  for (const part of parts) expect(part.right).toBeLessThanOrEqual(edge);
  expect(edge).toBeLessThanOrEqual(head.parentElement!.getBoundingClientRect().right);
  const anchor = head.querySelector('.step-anchor');
  if (anchor === null) return;
  const step = anchor.querySelector('.btn')!.getBoundingClientRect().width;
  if (!head.classList.contains('two-rows')) expect(anchor.getBoundingClientRect().width - step).toBeCloseTo(0, 1);
  // The step's button keeps its 350 px cap (D172) in either row, its anchor filling the second.
  expect(step).toBeLessThanOrEqual(350.01);
}

/** Letter-spacing stands in for a wider font, as Jenkins' is. */
const FONTS = [
  { font: 'the default font', letterSpacing: '' },
  { font: 'a wider font', letterSpacing: '0.12em' },
];

/** The page's letters spaced so, to the test's end. */
function spaced(letterSpacing: string): void {
  document.body.style.letterSpacing = letterSpacing;
  onTestFinished(() => {
    document.body.style.letterSpacing = '';
  });
}

beforeEach(() => page.viewport(1600, 720));

describe('A tight head in one row', () => {
  // A window 1500 px wide.
  test('gives way in the repo first, then the name above its floor, the ticket and the step’s name whole', async () => {
    const head = await headOf(
      {
        name: 'Camping in the hills has a long name that runs on past its row',
        ticket: 'PL-7',
        repo: 'pvginkel/a-repository-whose-name-runs-on-and-on',
        members: SIX.slice(0, 2),
        tasks: [planTask('a', 'in_progress', { title: 'Import' })],
      },
      780,
    );

    expect(twoRows(head)).toBe(false);
    expect(width(head.repo)).toBe(0);
    expect(cut(head.name)).toBe(true);
    expect(width(head.name)).toBeGreaterThan(PROJECT_NAME_FLOOR + 1);
    expect(cut(head.ticket)).toBe(false);
    expect(cut(head.stepName)).toBe(false);
    clear(head);
  });

  // A window 1440 px wide.
  test('then the step’s name once the name is at its floor, 250px, the members whole while the step’s name is above its own', async () => {
    const head = await headOf(
      { name: 'Camping in the hills has a long name that runs on', ticket: 'PL-7', members: SIX.slice(0, 3), tasks: [LONG_STEP] },
      720,
    );

    expect(twoRows(head)).toBe(false);
    expect(cut(head.name)).toBe(true);
    expect(width(head.name)).toBeCloseTo(PROJECT_NAME_FLOOR, 1);
    expect(cut(head.stepName)).toBe(true);
    expect(width(head.stepName)).toBeGreaterThan(NAME_FLOOR);
    expect(head.avatars.elements()).toHaveLength(3);
    expect(head.more.query()).toBeNull();
    clear(head);
  });

  // A window 1340 px wide.
  test('a name narrower than the floor gives way not at all, the step’s name giving way beside it', async () => {
    const head = await headOf({ name: 'Camping in May', ticket: 'PL-7', members: SIX.slice(0, 2), tasks: [LONG_STEP] }, 620);

    expect(twoRows(head)).toBe(false);
    expect(width(head.name)).toBeLessThan(PROJECT_NAME_FLOOR);
    expect(cut(head.name)).toBe(false);
    expect(cut(head.stepName)).toBe(true);
    clear(head);
  });

  // A window 1340 px wide.
  test('a name pressed to its own width shows whole, a fraction of a pixel in that width included', async () => {
    // The name a quarter of a pixel past a whole width: its text sized to nothing, a box of that width before it.
    const style = document.createElement('style');
    style.textContent =
      '[data-testid="project.name"] { font-size: 0; } [data-testid="project.name"]::before { content: ""; display: inline-block; width: 120.25px; height: 1px; }';
    document.head.append(style);
    onTestFinished(() => style.remove());
    const head = await headOf({ name: 'Camping in May', ticket: 'PL-7', members: SIX.slice(0, 2), tasks: [LONG_STEP] }, 620);

    expect(twoRows(head)).toBe(false);
    expect(cut(head.stepName)).toBe(true);
    expect(width(head.name)).toBeGreaterThanOrEqual(120.25);
    clear(head);
  });

  // A window 1800 px wide.
  test('the step button stands no wider than 350px, its name cut and its tooltip naming the steps in progress whole', async () => {
    const other = planTask('b', 'in_progress', { title: 'Another step in progress whose title is long as well' });
    const head = await headOf({ members: SIX.slice(0, 1), tasks: [LONG_STEP, other, planTask('c', 'done')] }, 1080);

    expect(twoRows(head)).toBe(false);
    expect(width(head.step)).toBeCloseTo(350, 1);
    expect(cut(head.stepName)).toBe(true);
    await expect.element(head.stepName).toHaveTextContent(LONG_STEP.title);
    await expect.element(head.step).toHaveAttribute('title', `1 of 3 steps done · in progress: ${LONG_STEP.title}; ${other.title}`);
    expect(cut(head.name)).toBe(false);
    clear(head);
  });

  // A window 1700 px wide.
  test('the name gives way only for what the step button takes at its cap, above its floor beside a step at 350px', async () => {
    const head = await headOf(
      { name: 'Camping in the hills has a long name that runs on', ticket: 'PL-7', members: SIX.slice(0, 3), tasks: [LONG_STEP] },
      980,
    );

    expect(twoRows(head)).toBe(false);
    expect(width(head.step)).toBeCloseTo(350, 1);
    expect(cut(head.name)).toBe(true);
    expect(width(head.name)).toBeGreaterThan(PROJECT_NAME_FLOOR + 1);
    clear(head);
  });

  // A window 1500 px wide: the repo given way and the name cut above its floor.
  test('a click on the ticket’s last pixels opens the ticket and flips no auto pilot', async () => {
    const tickets = linker({
      ticket_id_pattern: '[A-Z]+-\\d+',
      ticket_url_template: 'https://tracker.example.com/tickets/{id}',
      environment_link_base_url: null,
      environments: [],
    });
    // No flip is given to the head: one fails the test.
    const head = await headOf(
      {
        name: 'Port the recipe importer to the API',
        ticket: 'RB-12',
        repo: 'pvginkel/Recipes',
        members: SIX.slice(0, 2),
        tasks: [planTask('a', 'in_progress', { title: 'Write the importer' })],
      },
      780,
      { link: tickets },
    );
    expect(twoRows(head)).toBe(false);
    expect(width(head.repo)).toBe(0);
    const ticket = head.ticket.getByRole('link', { name: 'RB-12' });
    const box = boxOf(ticket);
    expect(box.right).toBeLessThanOrEqual(boxOf(head.autopilot).left);
    const opened = newTabs();
    await ticket.click({ position: { x: box.width - 0.5, y: box.height / 2 } });
    expect(opened).toEqual(['https://tracker.example.com/tickets/RB-12']);
    await expect.element(head.autopilot).toHaveAttribute('aria-checked', 'false');
  });

  // A window 1480 px wide.
  test.each(FONTS)('in $font, the members fold last to the first avatars and a count naming the rest, the names at their floors and the menu inside the head', async ({ letterSpacing }) => {
    spaced(letterSpacing);
    const head = await headOf(
      {
        name: 'Camping in the hills has a long name that runs on',
        ticket: 'RB-1207',
        repo: 'pvginkel/Recipes',
        members: SIX,
        tasks: [LONG_STEP],
        notes: [planNote('one')],
      },
      760,
    );

    await expect.element(head.more).toBeVisible();
    const avatars = head.avatars.elements();
    const shown = avatars.length;
    expect(shown).toBeGreaterThanOrEqual(1);
    const names = SIX.map(({ name }) => name);
    expect(avatars.map((avatar) => avatar.getAttribute('title'))).toEqual(names.slice(0, shown));
    await expect.element(head.more).toHaveTextContent(`+${6 - shown}`);
    await expect.element(head.more).toHaveAttribute('title', names.slice(shown).join(', '));
    expect(width(head.stepName)).toBeCloseTo(NAME_FLOOR, 0);
    expect(width(head.name)).toBeCloseTo(PROJECT_NAME_FLOOR, 1);
    expect(twoRows(head)).toBe(false);
    clear(head);
  });

  // The window from 1330 px to 1700.
  test('the members unfold as the head widens', async () => {
    const head = await headOf({ name: 'Camping in May', ticket: 'RB-12', members: SIX, tasks: [LONG_STEP], notes: [planNote('one')] }, 610);
    expect(twoRows(head)).toBe(false);
    await expect.element(head.more).toBeVisible();

    await head.redraw({ wide: 980 });
    await expect.element(head.avatars).toHaveLength(6);
    expect(head.more.query()).toBeNull();
    clear(head);
  });

  // A window 1200 px wide, whose draft's panel is the wider one.
  test('a draft’s chip, its members and its menu stay inside the head', async () => {
    const head = await headOf({ name: 'Camping has a name long enough to fill a project’s head on its own', state: 'draft', members: SIX }, 440);

    expect(boxOf(head.menuButton).top).toBeLessThan(boxOf(head.name).bottom);
    expect(cut(head.name)).toBe(true);
    expect(cut(head.draft)).toBe(false);
    clear(head);
  });
});

describe('A tight head in its two rows', () => {
  // A window 1200 px wide.
  test('the name has its row’s room, below its floor only where the row holds no more', async () => {
    const head = await headOf(
      {
        name: 'Camping has a name long enough to fill a project’s head on its own',
        archived: true,
        ticket: 'PILOT-1207',
        members: SIX.slice(0, 2),
        tasks: [LONG_STEP],
      },
      480,
    );

    expect(twoRows(head)).toBe(true);
    const [name, archived, autopilot] = [head.name, head.archived, head.autopilot].map(boxOf);
    expect(name.width).toBeLessThan(PROJECT_NAME_FLOOR);
    // The name, the chip, the ticket and the switch fill the row.
    expect(autopilot.right).toBeCloseTo(boxOf(head.root).right - 24, 0);
    expect(archived.left).toBeCloseTo(name.right + 12, 0);
    clear(head);
  });

  // A window 1280 px wide.
  test('gives way in the name once the repo has, the chips, the members and the icons whole, the menu inside the head', async () => {
    const head = await headOf(
      {
        name: 'Camping has a name long enough to fill a project’s head on its own',
        state: 'finished',
        archived: true,
        ticket: 'PL-7',
        repo: 'pvginkel/Example',
        members: SIX.slice(0, 2),
        tasks: [LONG_STEP],
        notes: [planNote('one')],
      },
      560,
    );

    expect(twoRows(head)).toBe(true);
    expect(cut(head.name)).toBe(true);
    for (const whole of [head.archived, head.finished, head.ticket, head.members]) expect(cut(whole)).toBe(false);
    expect(cut(head.root)).toBe(false);
    clear(head);
    await head.menuButton.click();
    expect(textsOf(head.screen.getByRole('menuitem'))).toEqual(['Bring back']);
  });

  // A window 1200 px wide.
  test('the step’s ring stays clear of the first member, and the ticket of the Finished chip', async () => {
    const head = await headOf({ name: 'Camping in the hills has a long name', state: 'finished', ticket: 'RB-12', members: SIX, tasks: [LONG_STEP] }, 480);

    expect(twoRows(head)).toBe(true);
    const [ring, avatar, ticket, finished] = [head.ring, head.avatars.first(), head.ticket, head.finished].map(boxOf);
    expect(ring.right).toBeLessThanOrEqual(avatar.left);
    expect(ticket.right).toBeLessThanOrEqual(finished.left);
    clear(head);
  });

  // A window 1490 px wide.
  test.each(FONTS)('an archived head in $font stands in its two rows once its parts at their floors run past it in one, and in one again once brought back', async ({ letterSpacing }) => {
    spaced(letterSpacing);
    const head = await headOf(
      { name: 'Camping in the hills has a long name', archived: true, ticket: 'PILOT-1207', members: SIX, tasks: [LONG_STEP], notes: [planNote('one')] },
      770,
    );
    clear(head);
    expect(twoRows(head)).toBe(true);

    await head.redraw({ now: { archived: false } });
    expect(head.archived.query()).toBeNull();
    expect(twoRows(head)).toBe(false);
    clear(head);
  });

  // A window 1200 px wide.
  test('stands so over the tab line of an open document, as with none', async () => {
    const line = (tabs: TabLine['tabs']): ReactNode => {
      const nothing = () => undefined;
      const shown: TabLine = { tabs, on: 'handbook', show: nothing, close: nothing, closeAll: nothing, shown: () => ({ close: nothing, scroll: 0, keep: nothing }) };
      return <DocTabLine draft={false} line={shown} tab={(tab) => <TabFace {...tab} title="Handbook" icon={NotebookText} />} />;
    };
    const head = await headOf(
      { name: 'Camping in the hills has a long name', archived: true, ticket: 'PILOT-1207', members: SIX, tasks: [LONG_STEP], notes: [planNote('one')] },
      480,
      {},
      line([]),
    );
    const tabs = head.screen.getByTestId('doc-tabs');
    expect(tabs.query()).toBeNull();
    expect(twoRows(head)).toBe(true);

    await head.redraw({ below: line([{ key: 'handbook', kind: 'handbook', id: null, path: 'handbook' }]) });
    await expect.element(tabs).toBeVisible();
    clear(head);
    expect(twoRows(head)).toBe(true);
    expect(boxOf(tabs).top).toBeCloseTo(boxOf(head.root).bottom, 0);
  });
});

describe('A tight head in a page hidden and shown again', () => {
  /** What gives way in it: its rows, its names' widths and how many of its members show. */
  const look = (head: Head) => ({
    rows: twoRows(head) ? 2 : 1,
    name: Math.round(width(head.name)),
    step: Math.round(width(head.stepName)),
    members: head.avatars.elements().length,
  });
  const LONG = { name: 'Camping in the hills has a long name that runs on', ticket: 'RB-1207', members: SIX, tasks: [LONG_STEP] };
  const SHORT = { ...LONG, name: 'Hut', tasks: [planTask('a', 'in_progress', { title: 'Go' })] };

  // In the first the names' floors decide the rows: with the least widths of the short ones, one row would do.
  test.each([500, 620, 720, 760])('stands as it did, and at %i px as on a page in sight where its names came meanwhile', async (wide) => {
    const inSight = [];
    for (const over of [LONG, SHORT]) {
      const head = await headOf(over, wide);
      const stood = look(head);
      const { className } = head.root.element();
      await hidePage();
      expect(head.root.element().className).toBe(className);
      expect(head.avatars.elements()).toHaveLength(stood.members);
      await showPage();
      expect(look(head)).toEqual(stood);
      inSight.push(stood);
      await head.screen.unmount();
    }

    const head = await headOf(SHORT, wide);
    for (const [index, now] of [LONG, SHORT].entries()) {
      await hidePage();
      await head.redraw({ now });
      await showPage();
      await settled();
      expect(look(head)).toEqual(inSight[index]);
      clear(head);
    }
    await head.screen.unmount();

    await hidePage();
    const later = await headOf(LONG, wide);
    await showPage();
    await settled();
    expect(look(later)).toEqual(inSight[0]);
  });
});
