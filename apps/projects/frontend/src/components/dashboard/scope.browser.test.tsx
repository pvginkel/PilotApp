/**
 * The scope's chips, the filter picker and a dimension's pane as they are drawn (scope.tsx; F162.4), on
 * the values the test gives: a chip its sign, its words and its ×, each press the state the view moves
 * to; the picker the parts and the attributes, no time; the pane's Esc. What a chip's words cut is
 * scope.test.ts's, and the values themselves, their search and what a chip keeps are the server's.
 */

import { expect, test } from 'vitest';
import { userEvent } from 'vitest/browser';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { DIMENSIONS, dimension, WORDS } from '@/testing/dashboard';
import { scopeOf } from '@/testing/scope';

const NAMES: Record<string, string> = {
  r1: 'Recipes',
  b1: 'Bikes',
  t1: 'Turn 1 · person',
  t2: 'Turn 2 · person',
  t3: 'Turn 2 · continuation',
  t4: 'Turn 1 · brief',
};
const label = (_: string, value: string | null) => NAMES[value!];

const PROJECTS = [
  { key: 'b1', label: 'Bikes', cost: 1.18, count: 3 },
  { key: 'r1', label: 'Recipes', cost: 1.11, count: 13 },
];

test('a filter’s chip names its values, cut before "n more", every value in its tooltip, at most 300 px wide', async () => {
  const { chips, chip } = await scopeOf('t=all&by=project&m=cost.sum&c=project:b1,r1&c=pturn:t3,t1,t2,t4', { label });
  await expect.element(chips).toHaveLength(2);
  const [projects, turns] = [chip(0), chip(1)];

  await expect.element(projects.words).toHaveTextContent('Project: Bikes, Recipes');
  await expect.element(turns.words).toHaveTextContent('Pilot turn: Turn 2 · continuation, Turn 1 · person, 2 more');
  expect(turns.words.element().getAttribute('title')).toMatch(/^Pilot turn: Turn 2 · continuation, Turn 1 · person, Turn 2 · person, Turn 1 · brief\n/);
  expect(boxOf(turns.root).width).toBeLessThanOrEqual(300);
  expect(turns.sign.element().getAttribute('aria-label')).toMatch(/^Filters\./);
});

test('a chip flips between a filter and a mark by its sign; its pane makes it Is not, only "is not" marked out; its × removes it, each a move of the view’s', async () => {
  const { chips, chip, pane, moves } = await scopeOf('t=all&by=project&m=cost.sum&c=project:b1,r1&c=project:r1&col=none', { label, values: PROJECTS });
  await expect.element(chips).toHaveLength(2);
  const flipped = chip(1);
  await expect.element(flipped.words).toHaveTextContent('Project: Recipes');
  await expect.element(flipped.root).toHaveClass('filter');

  await flipped.sign.click();
  await expect.element(flipped.root).toHaveClass('mark');
  await expect.element(flipped.root).not.toHaveClass('filter');
  await flipped.sign.click();
  await expect.element(flipped.root).toHaveClass('filter');

  await flipped.words.click();
  await expect.element(pane.values).toHaveLength(2);
  await expect.element(pane.values.filter({ hasText: 'Recipes' }).getByRole('checkbox')).toBeChecked();
  await expect.element(pane.values.filter({ hasText: 'Bikes' }).getByRole('checkbox')).not.toBeChecked();
  await pane.isNot.click();
  await pane.apply.click();

  await expect.element(pane.root).not.toBeInTheDocument();
  await expect.element(flipped.words).toHaveTextContent('Project is not: Recipes');
  await expect.element(flipped.not).toHaveTextContent('is not');
  const weightOf = (element: Element) => getComputedStyle(element).fontWeight;
  expect(weightOf(flipped.not.element())).toBe('700');
  expect(weightOf(flipped.words.element().querySelector('.on')!)).not.toBe('700');

  await flipped.remove.click();
  await expect.element(chips).toHaveLength(1);
  const moved = (written: string) => `t=all&by=project&m=cost.sum&c=project:b1,r1${written}&col=none`;
  expect(moves).toEqual([moved('&c=~project:r1'), moved('&c=project:r1'), moved('&c=!project:r1'), moved('')]);
});

test('the picker lists the parts and the attributes, and no time', async () => {
  const dimensions = [
    ...DIMENSIONS.dimensions!,
    dimension('model', 'attribute', { label: 'Model' }),
    dimension('qweek', 'time', { label: 'Quota week' }),
    dimension('day', 'time', { label: 'Day' }),
    dimension('weekday', 'time', { label: 'Weekday' }),
    dimension('hod', 'time', { label: 'Hour of day' }),
    dimension('session_start', 'order', { label: 'Pilot session, in the order created', base: 'psession' }),
  ];
  const scope = await scopeOf('t=all&by=project&m=cost.sum', { words: { ...WORDS, dimensions: { ...DIMENSIONS, dimensions } } });

  await scope.addFilter.click();

  await expect.element(scope.dimensions('Parts').first()).toBeVisible();
  expect(textsOf(scope.dimensions('Parts'))).toEqual(['Project', 'Pilot session', 'Pilot turn', 'Conversation', 'Call']);
  expect(textsOf(scope.dimensions('Attributes'))).toEqual(['Source', 'Model']);
  expect(scope.picker.elements()).toHaveLength(7);
});

test('Esc in a dimension’s pane, its search focused as it opens, clears what is typed, then closes the pane, a chip’s pane too', async () => {
  const scope = await scopeOf('t=all&by=project&m=cost.sum&c=project:b1,r1', { label, values: PROJECTS });
  const { chips, chip, pane } = scope;
  await scope.addFilter.click();
  await scope.dimensions('Parts').getByText('Pilot session', { exact: true }).click();
  await expect.element(pane.search).toHaveFocus();
  await pane.search.fill('spices');

  await userEvent.keyboard('{Escape}');

  await expect.element(pane.search).toHaveValue('');
  await expect.element(pane.root).toBeVisible();
  await userEvent.keyboard('{Escape}');
  await expect.element(pane.root).not.toBeInTheDocument();

  await chip(0).words.click();
  await expect.element(pane.search).toHaveFocus();
  await userEvent.keyboard('{Escape}');
  await expect.element(pane.root).not.toBeInTheDocument();
  await expect.element(chips).toHaveLength(1);
});

test('a value with no name of its own, a sitting, is named in a chip and in its pane as the view names it', async () => {
  const key = '2026-10-30T09:46:10Z';
  const { chip, pane } = await scopeOf(`t=all&by=sitting&m=cost.sum&c=sitting:${encodeURIComponent(key)}`, {
    words: { ...WORDS, dimensions: { ...DIMENSIONS, dimensions: [dimension('sitting', 'part', { label: 'Sitting' })] } },
    label: () => '30 Oct 10:46',
    values: [{ key, label: null, cost: 1.18, count: 3 }],
  });
  await expect.element(chip(0).words).toHaveTextContent('Sitting: 30 Oct 10:46');

  await chip(0).words.click();

  await expect.element(pane.labels).toHaveTextContent('30 Oct 10:46');
});
