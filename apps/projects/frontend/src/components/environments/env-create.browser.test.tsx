/**
 * Create in the Environments popup (F177.2, F177.10): the head's +, pressed while Create's view
 * stands in the list's place, and the ways back; the repositories an answer lists, its empty lines,
 * a read that failed and the keys; a press asking "Create an environment for <repo>?" in the one
 * question; created, the view back on the default list and the new environment scrolled into view as
 * it arrives; refused, a toast, the question standing. When the repositories are read is
 * use-repo-search.test.ts's; what is read and created on KubeCoder, a refusal of its own and the new
 * environment arriving live are tests/chats/popup-create.spec.ts's.
 */

import type { ComponentProps } from 'react';
import { expect, test, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { CreateView, type CreateProps } from '@/components/environments/env-create';
import type { Refusal } from '@/hooks/use-env-acts';
import type { RepoListing } from '@/hooks/use-repo-search';
import type { FleetEnvironment } from '@/lib/fleet';
import { boxOf, scrolled, textsOf } from 'pilot-ui/testing/boxes';
import { envPopup } from '@/testing/env-popup';
import { environment } from '@/testing/fleet';
import { held } from 'pilot-ui/testing/held';
import { mount, newToasts } from '@/testing/mount';

type ViewProps = ComponentProps<typeof CreateView>;

const RECENT = ['example/First', 'example/Second', 'example/Third'];
/** The id of the environment a Create makes, which sorts after the others. */
const CREATED = 'zz-created';

/** An answer listing `repositories`, KubeCoder's recent ones unless it answers a text. */
const listing = (repositories: string[] | null, over: Partial<RepoListing> = {}): RepoListing => ({ query: '', repositories, reason: null, detail: null, ...over });

interface Given {
  /** What Create's press comes to: the controller's refusal, or null for one created. */
  create?: ViewProps['onCreate'];
  /** The fleet's environments. */
  environments?: FleetEnvironment[];
}

/** The popup, opened, with Create's view on KubeCoder's recent repositories. */
async function creatable({ create = () => Promise.resolve(null), environments = [environment('lab-1')] }: Given = {}) {
  const answer = listing(RECENT);
  const [onAsk, onCreate, toasts] = [vi.fn(), vi.fn(create), newToasts()];
  function Creating({ onBack, onCreated, testId }: CreateProps) {
    const created = async (repo: string): Promise<Refusal | null> => {
      const refusal = await onCreate(repo);
      if (refusal === null) onCreated(CREATED);
      return refusal;
    };
    return <CreateView listing={answer} onQuery={vi.fn()} onAsk={onAsk} onCreate={created} onBack={onBack} testId={testId} />;
  }
  const popup = await envPopup({ environments, create: Creating }, { toasts });
  const { part, question } = popup;
  return {
    ...popup,
    body: part('body'),
    plus: part('plus'),
    create: part('create'),
    find: part('create.find'),
    repos: part('create.repo'),
    repo: (name: string) => part('create').css(`[data-repo="${name}"]`),
    highlighted: part('create').css('.ek-repo.hl'),
    ask: question('create.repo'),
    onAsk,
    onCreate,
    toasts,
  };
}

/** Create's view alone, by its parts, `answer` drawing it on the next answer. */
async function viewOf(first: RepoListing) {
  const onQuery = vi.fn<ViewProps['onQuery']>();
  const on = (now: RepoListing) => (
    <div className="envpop">
      <CreateView listing={now} onQuery={onQuery} onAsk={vi.fn()} onCreate={vi.fn()} onBack={vi.fn()} testId="envs" />
    </div>
  );
  const screen = await mount(on(first));
  const part = (name: string) => screen.getByTestId(`envs.create.${name}`);
  return {
    onQuery,
    answer: (next: RepoListing) => screen.rerender(on(next)),
    find: part('find'),
    repos: part('repo'),
    highlighted: screen.css('.ek-repo.hl'),
    none: part('none'),
    failed: part('failed'),
  };
}

test('the head’s +, between the eye and Help, swaps the list for Create’s view, pressed while it shows; the +, its arrow, Esc and the eye go back to a list', async () => {
  const { part, root, opener, body, plus, create, find, repos, highlighted } = await creatable();
  await expect.element(body).toBeVisible();
  const head = part('head').css('button, a').elements();
  expect(head.map((act) => act.getAttribute('data-testid'))).toEqual(['envs.swap', 'envs.plus', 'envs.help', 'envs.close']);
  await expect.element(plus).toHaveAttribute('title', 'Create Environment');
  await expect.element(plus).toHaveAccessibleName('Create Environment');
  await expect.element(plus).toHaveAttribute('aria-pressed', 'false');
  await expect.element(plus).not.toHaveClass('on');

  await plus.click();
  await expect.element(create).toBeVisible();
  await expect.element(body).not.toBeVisible();
  await expect.element(plus).toHaveAttribute('aria-pressed', 'true');
  await expect.element(plus).toHaveClass('on');
  await expect.element(create).toMatchTextContent('Create an environment');
  await expect.element(part('create.back')).toHaveAttribute('title', 'Back to the environments');
  await expect.element(find).toHaveFocus();
  await expect.element(find).toHaveAttribute('placeholder', 'Pick a recent repository, or type to search');
  expect(textsOf(repos)).toEqual(RECENT);
  expect(textsOf(highlighted)).toEqual([RECENT[0]]);

  // The + again.
  await plus.click();
  await expect.element(create).not.toBeInTheDocument();
  await expect.element(body).toBeVisible();
  await expect.element(plus).toHaveAttribute('aria-pressed', 'false');

  // Its arrow, the popup taking the focus.
  await plus.click();
  await part('create.back').click();
  await expect.element(create).not.toBeInTheDocument();
  await expect.element(body).toBeVisible();
  await expect.element(root).toHaveFocus();

  // Esc in its field goes back, and leaves the popup open; a second Esc closes it.
  await plus.click();
  await expect.element(find).toHaveFocus();
  await userEvent.keyboard('{Escape}');
  await expect.element(create).not.toBeInTheDocument();
  await expect.element(root).toHaveFocus();
  await userEvent.keyboard('{Escape}');
  await expect.element(root).not.toBeInTheDocument();

  // The eye shows the hidden list; opened again, the popup is on the default list.
  await opener.click();
  await plus.click();
  await part('swap').click();
  await expect.element(create).not.toBeInTheDocument();
  await expect.element(part('description')).toHaveTextContent('hidden');
  await part('close').click();
  await opener.click();
  await expect.element(body).toBeVisible();
  expect(create.query()).toBeNull();
  await expect.element(plus).toHaveAttribute('aria-pressed', 'false');
});

test('with nothing typed the recent repositories, typed the search’s, the last answer standing until the next; each with its line where it has none', async () => {
  const { onQuery, answer, find, repos, highlighted, none } = await viewOf(listing([]));
  const [alpha, alpine] = ['example/Alpha', 'example/Alpine'];
  await expect.element(none).toHaveTextContent('No repository has been used yet — type to search.');
  expect(repos.elements()).toEqual([]);

  await find.fill('  example alp  ');
  expect(onQuery.mock.calls).toEqual([['  example alp  ']]);
  await expect.element(none).toHaveTextContent('No repository has been used yet — type to search.');
  await answer(listing([alpha, alpine], { query: 'example alp' }));
  expect(textsOf(repos)).toEqual([alpha, alpine]);
  expect(none.query()).toBeNull();
  expect(textsOf(highlighted)).toEqual([alpha]);

  await find.fill('example zz');
  expect(textsOf(repos)).toEqual([alpha, alpine]);
  await answer(listing([], { query: 'example zz' }));
  await expect.element(none).toHaveTextContent('No repository matches “example zz”.');
  expect(repos.elements()).toEqual([]);

  // Cleared, the recent ones again.
  await find.fill(' ');
  await answer(listing([]));
  await expect.element(none).toHaveTextContent('No repository has been used yet — type to search.');
});

test('a read that failed says "Repositories could not be read — <cause>", in the controller’s words', async () => {
  const { answer, repos, none, failed } = await viewOf(listing(['example/Recent']));
  expect(repos.elements()).toHaveLength(1);
  expect(failed.query()).toBeNull();

  await answer(listing(null, { query: 'example', reason: 'GitHub could not be reached', detail: 'no whitelisted namespace could be enumerated' }));
  await expect.element(failed).toHaveTextContent('Repositories could not be read — GitHub could not be reached — no whitelisted namespace could be enumerated');
  expect(repos.elements()).toEqual([]);
  expect(none.query()).toBeNull();

  await answer(listing(null, { reason: 'the controller does not answer' }));
  await expect.element(failed).toHaveTextContent('Repositories could not be read — the controller does not answer');
});

test('↓ and ↑ move over the repositories, round their ends; Enter asks for the one highlighted, its head alone, Create in the primary; Cancel creates nothing, and Esc goes back', async () => {
  const { root, plus, create, repo, highlighted, ask, onCreate } = await creatable();
  await plus.click();
  expect(textsOf(highlighted)).toEqual([RECENT[0]]);
  await userEvent.keyboard('{ArrowDown}');
  expect(textsOf(highlighted)).toEqual([RECENT[1]]);
  await userEvent.keyboard('{ArrowDown}{ArrowDown}');
  expect(textsOf(highlighted)).toEqual([RECENT[0]]);
  await userEvent.keyboard('{ArrowUp}');
  expect(textsOf(highlighted)).toEqual([RECENT[2]]);
  await expect.element(highlighted).toHaveAttribute('aria-selected', 'true');

  await userEvent.keyboard('{Enter}');
  await expect.element(ask.root).toHaveAttribute('role', 'dialog');
  await expect.element(ask.head).toHaveTextContent(`Create an environment for ${RECENT[2]}?`);
  expect(ask.lines.elements()).toEqual([]);
  await expect.element(ask.yes).toHaveTextContent('Create');
  await expect.element(ask.yes).toHaveClass('btn-primary');
  await expect.element(ask.yes).toHaveAttribute('title', `Create an environment for ${RECENT[2]}`);
  await expect.element(ask.cancel).toHaveFocus();
  await expect.element(repo(RECENT[2])).toHaveClass('asking');

  await ask.cancel.click();
  await expect.element(ask.root).not.toBeInTheDocument();
  await expect.element(repo(RECENT[2])).toHaveFocus();
  await userEvent.keyboard('{Escape}');
  await expect.element(create).not.toBeInTheDocument();
  await expect.element(root).toBeVisible();

  // A press asks too.
  await plus.click();
  await repo(RECENT[1]).click();
  await expect.element(ask.head).toHaveTextContent(`Create an environment for ${RECENT[1]}?`);
  await ask.layer.click({ position: { x: 5, y: 5 } });
  await expect.element(ask.root).not.toBeInTheDocument();
  await expect.element(create).toBeVisible();
  expect(onCreate).not.toHaveBeenCalled();
});

test('a press on a repository ends the search as its question opens, over the rows it was pressed in', async () => {
  const { plus, repos, repo, ask, onAsk } = await creatable();
  await plus.click();
  expect(onAsk).not.toHaveBeenCalled();
  await repo(RECENT[1]).click();
  await expect.element(ask.head).toHaveTextContent(`Create an environment for ${RECENT[1]}?`);
  expect(onAsk).toHaveBeenCalledTimes(1);
  expect(textsOf(repos)).toEqual(RECENT);
});

test('Create takes the view back to the default list, the popup taking the focus, the new environment scrolled into view as it arrives', async () => {
  // Rows enough for the list to scroll.
  const environments = Array.from({ length: 24 }, (_, at) => environment(`lab-${at + 10}`));
  const { part, root, redraw, env, body, plus, create, repo, ask, onCreate, toasts } = await creatable({ environments });
  await part('swap').click();
  await expect.element(part('swap')).toHaveAttribute('title', 'Back');
  await plus.click();
  await repo(RECENT[1]).click();
  await ask.yes.click();
  await expect.element(ask.root).not.toBeInTheDocument();
  expect(onCreate.mock.calls).toEqual([[RECENT[1]]]);
  await expect.element(create).not.toBeInTheDocument();
  // The default list: its swap is the eye.
  await expect.element(part('swap')).toHaveAttribute('title', 'Show hidden environments');
  await expect.element(env('lab-10').row).toBeVisible();
  expect(scrolled(body).top).toBe(0);

  await redraw({ environments: [...environments, environment(CREATED, { name: null, repo: RECENT[1] })] });
  await expect.element(env(CREATED).name).toHaveTextContent(CREATED);
  const [row, list] = [boxOf(env(CREATED).row), boxOf(body)];
  expect(scrolled(body).top).toBeGreaterThan(0);
  expect(row.top).toBeGreaterThanOrEqual(list.top);
  expect(row.bottom).toBeLessThanOrEqual(list.bottom);
  await expect.element(root).toHaveFocus();
  expect(toasts.showError).not.toHaveBeenCalled();
});

test('a create KubeCoder refuses is a toast, "The environment was not created — <cause>", the question standing', async () => {
  const write = held();
  const { plus, create, repo, ask, onCreate, toasts } = await creatable({
    create: () => write.promise.then(() => ({ reason: "namespace 'example' is not whitelisted", detail: null })),
  });
  await plus.click();
  await repo(RECENT[0]).click();
  await ask.yes.click();
  await expect.element(ask.yes).toBeDisabled();
  expect(toasts.showError).not.toHaveBeenCalled();

  write.resolve();
  await expect.element(ask.yes).toBeEnabled();
  expect(toasts.showError.mock.calls).toEqual([["The environment was not created — namespace 'example' is not whitelisted"]]);
  await expect.element(ask.root).toBeVisible();
  await expect.element(create).toBeVisible();
  await ask.cancel.click();
  await expect.element(ask.root).not.toBeInTheDocument();
  expect(onCreate.mock.calls).toEqual([[RECENT[0]]]);
});

test('on a phone the head’s + puts the pick in the screen’s body', async () => {
  await page.viewport(390, 844);
  const { root, part, body, plus, create, repos } = await creatable();
  await plus.click();
  await expect.element(create).toBeVisible();
  expect(textsOf(repos)).toEqual(RECENT);
  const [sheet, view] = [boxOf(root), boxOf(create)];
  expect(view.left).toBeGreaterThanOrEqual(sheet.left);
  expect(view.right).toBeLessThanOrEqual(sheet.right);
  await part('create.back').click();
  await expect.element(body).toBeVisible();
});
