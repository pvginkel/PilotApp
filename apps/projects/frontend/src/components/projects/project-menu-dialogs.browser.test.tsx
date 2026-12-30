/**
 * The dialogs a project's menu asks in (F5.1, F6, F128, F151.1), in D010's words: what each says, the
 * project's name linked in its title; Finish's count of the open items that close unanswered, and
 * Finish's and Archive's names of the running sessions they stop; what cancels one, writing nothing,
 * and what its act writes; and the focus on Cancel as it opens and back on the menu's button as it
 * closes. That the count and the names are the record's, and what a write changes on the page, are
 * tests/projects/project-menu.spec.ts's.
 */

import { describe, expect, test, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import type { ProjectHead } from '@/hooks/use-projects';
import { linker } from '@/lib/links';
import { textsOf } from 'pilot-ui/testing/boxes';
import { mount, newToasts } from '@/testing/mount';
import { projectHead, runningWork } from '@/testing/project';
import { WholeProjectHead } from '@/testing/project-head';

type Ask = 'finish' | 'reopen' | 'take-over' | 'archive' | 'bring-back';

const REPOS = linker({ ticket_id_pattern: '[A-Z]+-\\d+', ticket_url_template: null, environment_link_base_url: null, environments: [] });

const NAME = 'Port to pvginkel/Example';
const PILOT_LINE = 'Pilot starts nothing more, and auto pilot’s permissions end with the project.';
const ARCHIVE_LINE = 'It leaves the project list for Archived, at the list’s foot.';

const ARCHIVING = {
  ask: 'archive',
  title: `Archive ${NAME}?`,
  lines: [ARCHIVE_LINE],
  note: 'Nothing is deleted: Bring back returns it where it was.',
  act: 'Archive project',
  kind: 'archived',
} as const;

interface Asked {
  ask: Ask;
  of: string;
  project: Partial<ProjectHead>;
  title: string;
  lines: readonly string[];
  note?: string;
  act: string;
  /** The transition its act writes. */
  kind: string;
}

// No environments line and no YouTrack checkbox (X41), nothing about the notifications (D011).
const ASKED: Asked[] = [
  {
    ask: 'finish',
    of: 'an open project',
    project: { open_items: 3 },
    title: `Finish ${NAME}?`,
    lines: ['3 open items close unanswered.', PILOT_LINE],
    note: 'The timeline and the chat stay, and the project can be reopened.',
    act: 'Finish project',
    kind: 'finished',
  },
  {
    ask: 'reopen',
    of: 'a finished project',
    project: { state: 'finished' },
    title: `Reopen ${NAME}?`,
    lines: ['Pilot takes the plan up where it stood.', 'Auto pilot stays off until you turn it on.'],
    act: 'Reopen project',
    kind: 'reopened',
  },
  {
    ask: 'take-over',
    of: 'an unattended project',
    project: { unattended: true },
    title: `Take ${NAME} over?`,
    lines: ['From now on you create, finish and archive it; Pilot no longer does.'],
    act: 'Take it over',
    kind: 'unattended_off',
  },
  { ...ARCHIVING, of: 'a draft', project: { state: 'draft' } },
  { ...ARCHIVING, of: 'an open project', project: {} },
  { ...ARCHIVING, of: 'a finished project', project: { state: 'finished' } },
  {
    ask: 'bring-back',
    of: 'an archived project',
    project: { archived: true },
    title: `Bring back ${NAME}?`,
    lines: ['It returns to the project list, where it was.'],
    act: 'Bring back',
    kind: 'brought_back',
  },
];

/** The head of a project, its menu's writes the test's call, and `ask`'s dialog by its parts. */
async function drawn(ask: Ask, project: Partial<ProjectHead>, onTransition: () => Promise<unknown> = () => Promise.reject(new Error('A write'))) {
  await page.viewport(1600, 720);
  const written = vi.fn<(kind: string) => Promise<unknown>>(onTransition);
  const toasts = newToasts();
  const screen = await mount(<WholeProjectHead project={projectHead({ name: NAME, ...project })} width={900} onTransition={written} />, { link: REPOS, toasts });
  const [button, item] = [screen.getByTestId('project.menu.button'), screen.getByTestId(`project.menu.${ask}`)];
  const part = (name: string) => page.getByTestId(`project.${ask}-dialog.${name}`);
  return {
    button,
    written,
    toasts,
    dialog: {
      root: page.getByTestId(`project.${ask}-dialog`),
      backdrop: part('backdrop'),
      title: part('title'),
      lines: part('line'),
      note: part('note'),
      cancel: part('cancel'),
      confirm: part('confirm'),
    },
    choose: async () => {
      await button.click();
      await item.click();
    },
    chooseWithKeys: async () => {
      (button.element() as HTMLElement).focus();
      await userEvent.keyboard('{Enter}');
      (item.element() as HTMLElement).focus();
      await userEvent.keyboard('{Enter}');
    },
  };
}

describe('A dialog of the project’s menu', () => {
  test.each(ASKED)('says at $ask of $of what it does, the name linked, and closes once its act is written, nothing toasted', async (asked) => {
    const { dialog, written, toasts, choose } = await drawn(asked.ask, asked.project, () => Promise.resolve());
    await choose();
    await expect.element(dialog.title).toHaveTextContent(asked.title);
    const link = dialog.title.getByRole('link', { name: 'pvginkel/Example' });
    await expect.element(link).toHaveAttribute('href', 'https://github.com/pvginkel/Example');
    expect(textsOf(dialog.lines)).toEqual(asked.lines);
    expect(textsOf(dialog.note)).toEqual(asked.note === undefined ? [] : [asked.note]);
    expect(textsOf(dialog.cancel)).toEqual(['Cancel']);
    expect(textsOf(dialog.confirm)).toEqual([asked.act]);
    // It says and asks nothing more.
    expect(textsOf(dialog.root)).toEqual([[asked.title, ...asked.lines, asked.note ?? '', 'Cancel', asked.act].join('')]);
    expect(dialog.root.css('input').elements()).toHaveLength(0);

    expect(written).not.toHaveBeenCalled();
    await dialog.confirm.click();
    await expect.element(dialog.root).not.toBeInTheDocument();
    expect(written.mock.calls).toEqual([[asked.kind]]);
    expect(toasts.showSuccess).not.toHaveBeenCalled();
  });

  test.each(ASKED)('closes on Esc, Cancel and a click beside it at $ask of $of, writing nothing', async ({ ask, project }) => {
    const { dialog, written, choose } = await drawn(ask, project);
    for (const cancel of [
      () => userEvent.keyboard('{Escape}'),
      () => dialog.cancel.click(),
      () => dialog.backdrop.click({ position: { x: 5, y: 5 } }),
    ]) {
      await choose();
      await expect.element(dialog.root).toBeVisible();
      await cancel();
      await expect.element(dialog.root).not.toBeInTheDocument();
    }
    expect(written).not.toHaveBeenCalled();
  });

  test('stays open on a refusal, its act to be pressed again', async () => {
    const { dialog, written, choose } = await drawn('take-over', { unattended: true });
    await choose();
    await dialog.confirm.click();
    await expect.poll(() => written.mock.calls).toEqual([['unattended_off']]);
    await expect.element(dialog.confirm).toBeEnabled();
    await expect.element(dialog.root).toBeVisible();
    await dialog.cancel.click();
    await expect.element(dialog.root).not.toBeInTheDocument();
  });
});

const SURVEYING = runningWork('w1', 'Surveying the stylesheets');
const RENAMING = { ...runningWork('w2', 'Renaming the badge'), state: 'held' as const };
const BOTH = '2 running sessions stop: Surveying the stylesheets and Renaming the badge.';

describe('What a dialog says stops and closes', () => {
  test.each<{ of: string; ask: Ask; project: Partial<ProjectHead>; lines: string[] }>([
    { of: 'one open item', ask: 'finish', project: { open_items: 1 }, lines: ['1 open item closes unanswered.', PILOT_LINE] },
    { of: 'no open item, the line left out', ask: 'finish', project: {}, lines: [PILOT_LINE] },
    { of: 'a running session, named', ask: 'finish', project: { running_work: [SURVEYING] }, lines: ['The running session stops: Surveying the stylesheets.', PILOT_LINE] },
    { of: 'two sessions, a held one among them, each named', ask: 'finish', project: { running_work: [SURVEYING, RENAMING] }, lines: [BOTH, PILOT_LINE] },
    { of: 'two sessions, a held one among them, each named', ask: 'archive', project: { running_work: [SURVEYING, RENAMING] }, lines: [BOTH, ARCHIVE_LINE] },
  ])('at $ask with $of', async ({ ask, project, lines }) => {
    const { dialog, choose } = await drawn(ask, project);
    await choose();
    await expect.element(dialog.root).toBeVisible();
    expect(textsOf(dialog.lines)).toEqual(lines);
  });
});

describe('The dialog’s focus', () => {
  test.each<{ ask: Ask; project: Partial<ProjectHead> }>([
    { ask: 'finish', project: {} },
    { ask: 'archive', project: {} },
    { ask: 'take-over', project: { unattended: true } },
    { ask: 'reopen', project: { state: 'finished' } },
    { ask: 'bring-back', project: { archived: true } },
  ])('$ask chosen with Enter puts it on Cancel, and Esc or Cancel back on the menu’s button', async ({ ask, project }) => {
    const { button, dialog, written, chooseWithKeys } = await drawn(ask, project);
    for (const key of ['{Escape}', '{Enter}']) {
      await chooseWithKeys();
      await expect.element(dialog.root).toBeVisible();
      await expect.element(dialog.cancel).toHaveFocus();
      await userEvent.keyboard(key);
      await expect.element(dialog.root).not.toBeInTheDocument();
      await expect.element(button).toHaveFocus();
    }
    expect(written).not.toHaveBeenCalled();
  });
});
