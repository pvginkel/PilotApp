/** + Measure (measure-heads.tsx; F163.4): the card's head's first at the right, the catalogue's measures in their groups, the ratios last, one picked joining the view's columns at their end. The ratios a person makes there are ratio-form.browser.test.tsx's. */

import type { ComponentProps } from 'react';
import { expect, test, vi } from 'vitest';
import { CardHeadFrame } from '@/components/dashboard/card-head';
import { AddMeasureBody, MeasureMenuBody } from '@/components/dashboard/measure-heads';
import type { Words } from '@/lib/dashboard/describe';
import { textsOf } from 'pilot-ui/testing/boxes';
import { HeadedView } from '@/testing/dash';
import { answerAt, figure, MEASURES, WORDS } from '@/testing/dashboard';
import { mount } from '@/testing/mount';

const ratio = (key: string, label: string) => ({ ...MEASURES.ratios![0], key, label });
const words: Words = {
  ...WORDS,
  measures: {
    ...MEASURES,
    facts: [...MEASURES.facts!, { key: 'event', label: 'Events', counts: 'events', grain: 'event' }, { key: 'unit', label: 'Work units', counts: 'units', grain: 'unit' }],
    figures: [...MEASURES.figures!, figure('tokens', 'Tokens', 'call'), figure('events', 'Events', 'event', 'count'), figure('units', 'Work units', 'unit', 'count')],
    ratios: [ratio('overhead', 'Overhead ratio'), ratio('miss_share', 'Miss-cost share'), ratio('rework_share', 'Rework share'), ...MEASURES.ratios!, ratio('person_spend', 'Spend a call')],
  },
};

const Menu: ComponentProps<typeof AddMeasureBody>['menu'] = (menu) => <MeasureMenuBody {...menu} stored={[]} form={() => null} />;

test('leads the head’s right group, the catalogue’s measures in their groups, the ratios last; one picked joins the columns at their end, the entry in place', async () => {
  const onState = vi.fn<(state: string, replace: boolean) => void>();
  const screen = await mount(
    <HeadedView
      from="t=all&by=project&m=cost.sum"
      words={words}
      answer={(state) => answerAt(state, { Bikes: { 'cost.sum': 1.18 } })}
      onState={onState}
      head={(state, place) => (
        <CardHeadFrame
          state={state}
          rows={undefined}
          words={words}
          tools={null}
          options={null}
          addMeasure={<AddMeasureBody state={state} words={words} onState={place} pending={false} onRemove={vi.fn()} menu={Menu} />}
          byPanel={() => null}
          colorPanel={() => null}
          onItems={vi.fn()}
          onState={place}
        />
      )}
    />,
  );
  const names = screen.getByTestId('dashboard.heads.measure');
  await expect.element(names).toHaveTextContent('Cost');
  const add = screen.getByTestId('dashboard.add-measure');
  expect(screen.css('.dash-cardbar-part.end').getByRole('button').first().element()).toBe(add.element());
  await expect.element(add).toHaveTextContent('Measure');

  await add.click();

  const groups = screen.getByTestId('dashboard.add-measure.group');
  const entry = (name: string) => screen.getByTestId('dashboard.add-measure.list').getByRole('button', { name, exact: true });
  await expect.element(groups).toHaveLength(5);
  expect(textsOf(groups.css('.menu-head'))).toEqual(['Calls', 'Pilot turns', 'Events', 'Work units', 'Ratios']);
  // The built-in ratios first, then the stored ones.
  expect(textsOf(groups.last().getByTestId('dashboard.add-measure.entry.pick'))).toEqual(['Overhead ratio', 'Miss-cost share', 'Rework share', 'Cost per call', 'Spend a call']);
  await expect.element(entry('Cost')).toHaveAttribute('aria-current', 'true');
  await entry('Tokens').click();

  await expect.poll(() => textsOf(names)).toEqual(['Cost', 'Tokens']);

  await add.click();
  await entry('Cost per call').click();

  await expect.poll(() => textsOf(names)).toEqual(['Cost', 'Tokens', 'Cost per call']);
  expect(onState.mock.calls).toEqual([
    ['t=all&by=project&m=cost.sum&m=tokens.sum&col=none', true],
    ['t=all&by=project&m=cost.sum&m=tokens.sum&m=r:per_call&col=none', true],
  ]);
});
