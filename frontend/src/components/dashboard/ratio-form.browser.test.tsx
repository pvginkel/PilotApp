/**
 * A custom ratio's form (ratio-form.tsx; F163.6), and where it opens: in + Measure by New ratio… and
 * by the pencil of a person's ratio, which a built-in one and one of the workflow's file lack, and by
 * Edit… in its heading's panel. What it hands to its save is the form as it stands, a change with the
 * note the form does not show; the save itself is tests/dashboard/ratios.spec.ts's.
 */

import { useState, type ComponentProps, type ComponentType } from 'react';
import { describe, expect, test, vi } from 'vitest';
import { page, type Locator } from 'vitest/browser';
import { AddMeasureBody, HeadPanelBody, MeasureMenuBody } from '@/components/dashboard/measure-heads';
import { RatioFormBody } from '@/components/dashboard/ratio-form';
import { FilterPickerBody, ValuePaneBody } from '@/components/dashboard/scope';
import type { Heads } from '@/hooks/use-measure-heads';
import type { Words } from '@/lib/dashboard/describe';
import { sidesOf } from '@/lib/dashboard/measures';
import type { CustomRatio } from '@/lib/dashboard/queries';
import { readState } from '@/lib/dashboard/state';
import { Dash, HeadedView } from '@/testing/dash';
import { answerAt, MEASURES, WORDS } from '@/testing/dashboard';
import { mount } from '@/testing/mount';

type Slot<Of> = Of extends ComponentType<infer Props> ? Props : never;
type Menu = ComponentProps<typeof MeasureMenuBody>;
type Form = ComponentProps<typeof RatioFormBody>;

const ratioOf = (key: string, name: string, origin: CustomRatio['origin'], over: Partial<CustomRatio> = {}): CustomRatio => ({
  id: `ratio-${key}`,
  key,
  name,
  origin,
  numerator: 'cost.sum',
  denominator: 'calls.count',
  format: 'usd',
  note: null,
  saved_at: '2026-11-20T09:00:00Z',
  system: false,
  offered: true,
  ...over,
});
/** A person's, in another format than its two sides are given where no one picks one. */
const SPEND = ratioOf('person_spend', 'Spend a call', 'person', { format: 'count', note: 'What a billed call costs' });
const STORED = [SPEND, ratioOf('spec_per_turn', 'Spend a turn, loaded', 'workflow', { denominator: 'turns.count' })];

/** The catalogue with the ratios stored after its built-in one, its counts numbers. */
const words: Words = {
  ...WORDS,
  measures: {
    ...MEASURES,
    figures: MEASURES.figures!.map((figure) => (figure.aggregate === 'count' ? { ...figure, format: 'count' } : figure)),
    ratios: [...MEASURES.ratios!, ...STORED.map(({ key, name, origin, numerator, denominator }) => ({ key, label: name, line: null, format: 'usd' as const, origin, numerator, denominator }))],
  },
};

const save = vi.fn<(write: Parameters<Form['onSave']>[0]) => void>();
/** Ends the save under way, as the write's answer does: well, or refused, another ratio having the name. */
let ends: { well: () => void; taken: () => void };

function Pane(pane: Slot<ComponentProps<typeof FilterPickerBody>['pane']>) {
  const [search, setSearch] = useState('');
  const values = [
    { key: 'r1', label: 'Recipes', cost: 1.11, count: 13 },
    { key: 'b1', label: 'Bikes', cost: 1.18, count: 3 },
  ];
  return <ValuePaneBody {...pane} search={search} onSearch={setSearch} values={{ values, total: 2 }} changing={false} failed={false} onTold={() => undefined} nameField={() => null} />;
}
const Picker = (picker: Slot<Form['picker']>) => <FilterPickerBody {...picker} pane={Pane} />;

function RatioForm({ onSaved, ...form }: Slot<Menu['form']>) {
  const [sides, setSides] = useState(() => sidesOf(form.words.measures, form.ratio));
  return (
    <RatioFormBody
      {...form}
      sides={sides}
      onSide={(side, measure) => setSides((was) => ({ ...was, [side]: measure }))}
      label={(_, value) => (value === 'r1' ? 'Recipes' : 'Bikes')}
      pending={false}
      onSave={(write, refused) => {
        save(write);
        ends = { well: () => onSaved('person_made'), taken: () => refused(true) };
      }}
      picker={Picker}
    />
  );
}
const MenuOf: ComponentProps<typeof AddMeasureBody>['menu'] = (menu) => <MeasureMenuBody {...menu} stored={STORED} form={RatioForm} />;
const Panel: Heads['panel'] = (props) => <HeadPanelBody {...props} stored={STORED} threshold={() => null} form={RatioForm} />;

/** The form in `root`, by its parts. */
function formIn(root: Locator) {
  const part = (name: string) => root.getByTestId(`dashboard.ratio-form.${name}`);
  const side = (of: string) => ({ figure: part(`${of}.figure`), aggregate: part(`${of}.aggregate`), filters: part(`${of}.filter`), addFilter: part(`${of}.add-filter`) });
  return { root: root.getByTestId('dashboard.ratio-form').first(), name: part('name'), taken: part('taken'), numerator: side('numerator'), denominator: side('denominator'), format: part('format'), save: part('save'), back: part('back') };
}

/** + Measure's list opened, by its rows, its form and New ratio…. */
async function listOpened() {
  save.mockClear();
  const add = <AddMeasureBody state={readState('t=all&by=project&m=cost.sum')} words={words} onState={vi.fn()} pending={false} onRemove={vi.fn()} menu={MenuOf} />;
  const screen = await mount(
    <Dash
      head={
        <div className="dash-cardbar">
          <div className="dash-cardbar-part end">{add}</div>
        </div>
      }
    >
      {null}
    </Dash>,
  );
  await screen.getByTestId('dashboard.add-measure').click();
  return {
    screen,
    form: formIn(screen.getByTestId('dashboard.add-measure.pop')),
    newRatio: screen.getByTestId('dashboard.add-measure.new-ratio'),
    entry: (label: string) => {
      const row = screen.getByTestId('dashboard.add-measure.entry').filter({ has: page.getByText(label, { exact: true }) });
      const of = (name: string) => row.getByTestId(`dashboard.add-measure.entry.${name}`);
      return { row, pick: of('pick'), edit: of('edit'), remove: of('remove') };
    },
  };
}

describe('A custom ratio’s form', () => {
  test('of a new one opens on the cost over the Calls, its name focused, in the numerator’s format, a share for two counts; Save hands over the form as it stands', async () => {
    const { form, newRatio } = await listOpened();
    await newRatio.click();

    await expect.element(form.name).toHaveFocus();
    await expect.element(form.numerator.figure).toHaveValue('cost');
    await expect.element(form.numerator.aggregate).toHaveValue('sum');
    await expect.element(form.denominator.figure).toHaveValue('calls');
    await expect.element(form.denominator.aggregate).toHaveValue('count');
    // Cost in dollars over a count: the numerator's.
    await expect.element(form.format).toHaveValue('usd');

    await form.numerator.figure.selectOptions('calls');
    await expect.element(form.numerator.aggregate).toHaveValue('count');
    await form.denominator.figure.selectOptions('turns');
    // Two counts: a share.
    await expect.element(form.format).toHaveValue('share');
    await form.format.selectOptions('count');
    await form.name.fill('Calls a turn');
    await form.save.click();

    expect(save.mock.calls).toEqual([[{ name: 'Calls a turn', numerator: 'calls.count', denominator: 'turns.count', format: 'count' }]]);
  });

  test('takes on a side a filter of its own, picked in a dimension’s pane, with no mark and no quick filter', async () => {
    const { screen, form, newRatio } = await listOpened();
    await newRatio.click();
    await form.numerator.addFilter.click();
    await screen.getByRole('group', { name: 'Parts' }).getByText('Project', { exact: true }).click();
    await screen.getByTestId('dashboard.pane.value').filter({ hasText: 'Recipes' }).getByRole('checkbox').click();
    expect(screen.getByTestId('dashboard.pane.mark').query()).toBeNull();
    expect(screen.getByTestId('dashboard.pane.quick-filter').query()).toBeNull();
    await screen.getByTestId('dashboard.pane.apply').click();

    await expect.element(form.numerator.filters).toHaveTextContent('Project is Recipes');
    await form.name.fill('Recipes a call');
    await form.save.click();

    expect(save.mock.calls).toEqual([[{ name: 'Recipes a call', numerator: 'cost.sum(project=r1)', denominator: 'calls.count', format: 'usd' }]]);
  });

  test('of a person’s ratio opens on it by its pencil; a name another has is said under the field until it is typed over; a format picked stays; Save hands over the change with the ratio’s note', async () => {
    const { form, entry } = await listOpened();
    await entry('Spend a call').row.hover();
    await entry('Spend a call').edit.click();

    await expect.element(form.name).toHaveValue('Spend a call');
    await expect.element(form.numerator.figure).toHaveValue('cost');
    await expect.element(form.denominator.figure).toHaveValue('calls');
    await expect.element(form.format).toHaveValue('count');
    await form.name.fill('Spend a turn, loaded');
    await form.save.click();
    ends.taken();
    await expect.element(form.taken).toHaveTextContent('Another ratio has that name');

    await form.name.fill('Spend a Pilot turn');
    await expect.element(form.taken).not.toBeInTheDocument();
    await form.denominator.figure.selectOptions('turns');
    await expect.element(form.format).toHaveValue('count');
    await form.save.click();

    expect(save.mock.lastCall).toEqual([{ name: 'Spend a Pilot turn', numerator: 'cost.sum', denominator: 'turns.count', format: 'count', note: 'What a billed call costs' }]);
    // Saved, the list is back.
    ends.well();
    await expect.element(entry('Spend a call').pick).toBeVisible();
    expect(form.root.query()).toBeNull();
  });
});

test('A person’s ratio has a pencil and a × in + Measure under the pointer, a built-in one and one of the workflow’s file neither', async () => {
  const { entry } = await listOpened();
  for (const label of ['Cost per call', 'Spend a turn, loaded']) {
    const { row, pick, edit, remove } = entry(label);
    await row.hover();
    await expect.element(pick).toBeVisible();
    expect(edit.query()).toBeNull();
    expect(remove.query()).toBeNull();
  }
  const { row, edit, remove } = entry('Spend a call');
  // Shown under the pointer alone: they stand at opacity 0.
  for (const act of [edit, remove]) await expect.element(act).toHaveStyle({ opacity: '0' });
  await row.hover();
  for (const act of [edit, remove]) await expect.element(act).toHaveStyle({ opacity: '1' });
});

test('A person’s ratio’s heading’s panel has Edit…, its form in the panel’s place, whose arrow goes back; a built-in one’s and one of the workflow’s file’s has none', async () => {
  const state = 't=all&by=project&m=cost.sum&m=r:person_spend&m=r:per_call&m=r:spec_per_turn';
  const screen = await mount(<HeadedView from={state} words={words} answer={(at) => answerAt(at, { Bikes: {} })} panel={Panel} />);
  const pane = screen.getByTestId('dashboard.measure-pane');
  const part = (name: string) => pane.getByTestId(`dashboard.measure-pane.${name}`);
  const open = async (name: string) => {
    const head = screen.getByTestId('dashboard.measure').filter({ has: page.getByText(name, { exact: true }) });
    await head.hover();
    await head.getByTestId('dashboard.measure.menu').click();
    await expect.element(part('name')).toHaveTextContent(name);
  };
  for (const name of ['Cost per call', 'Spend a turn, loaded']) {
    await open(name);
    await expect.element(part('filter')).toBeVisible();
    expect(part('edit').query()).toBeNull();
    await part('close').click();
  }

  await open('Spend a call');
  await part('edit').click();
  const form = formIn(pane);
  await expect.element(form.name).toHaveValue('Spend a call');
  await expect.element(form.denominator.figure).toHaveValue('calls');
  await form.back.click();
  await expect.element(part('name')).toHaveTextContent('Spend a call');
});
