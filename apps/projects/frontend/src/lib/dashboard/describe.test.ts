/**
 * What a view draws, in the catalogue's words (F161.4), its time as the time picker shows it
 * collapsed (F162.2); and a measure's name, which its heading reads (F163.4): a figure's label, its
 * aggregate where it is not the figure's own, "per" the part its items are, a count of a part's items
 * the part's noun, its own filters after it; a ratio's name. A value of the By's or the color's reads
 * its label (F160.11), a sitting's the moment it began, a kind of token's its code in words, any
 * other its key.
 */

import { beforeEach, describe, expect, test } from 'vitest';
import { describe as describeView, measureWords, timeWords, valueName, type Words } from '@/lib/dashboard/describe';
import { readState } from '@/lib/dashboard/state';
import { stopClock } from 'pilot-ui/testing/clock';
import { dimension, DIMENSIONS, figure, MEASURES } from '@/testing/dashboard';

describe('A measure’s name', () => {
  const named = (written: string) => measureWords(readState(`m=${written}`).measures[0], { dimensions: DIMENSIONS, measures: MEASURES, time: undefined });

  test('is its figure’s label, its aggregate after it where it is not the figure’s own, “per” the part its items are, a count of a part’s items the part’s noun', () => {
    expect(named('cost.sum')).toBe('Cost');
    expect(named('calls.count')).toBe('Calls');
    expect(named('cost.median')).toBe('Cost (median)');
    expect(named('cost.median.conversation')).toBe('Cost per conversation (median)');
    expect(named('cost.sum.conversation')).toBe('Cost per conversation (sum)');
    expect(named('calls.count.conversation')).toBe('Conversations');
    expect(named('cost.sum(source=chat|pilot)')).toBe('Cost, where Source is chat or pilot');
    expect(named('cost.sum(!source=work)')).toBe('Cost, where Source is not work');
    expect(named('r:per_call')).toBe('Cost per call');
    expect(named('r:Spend:cost.sum/turns.count')).toBe('Spend');
  });
});

const week = (starts_at: string, ends_at: string, number: number | null, starts_on: string | null = null) => ({ starts_at, ends_at, week: number, year: 2026, starts_on, running: false });

/** The catalogue's words a view is described in, as much of each part as the views below name. */
const WORDS: Words = {
  dimensions: {
    part: 'dimensions',
    dimensions: [
      dimension('project', 'part', { label: 'Project' }),
      dimension('model', 'attribute', { label: 'Model' }),
      dimension('qweek', 'time', { label: 'Quota week' }),
      dimension('turn_seq', 'order', { label: 'Pilot turn, in the order sent', base: 'pturn' }),
      dimension('pturn', 'part', { label: 'Pilot turn' }),
    ],
  },
  measures: {
    part: 'measures',
    figures: [figure('cost', 'Cost', 'call'), figure('ctx', 'Peak context', 'call', 'max')],
    aggregates: [{ key: 'median', label: 'Median', line: '' }],
    ratios: [{ key: 'overhead', label: 'Overhead ratio', line: null, format: 'share', origin: null, numerator: 'cost.sum', denominator: 'cost.sum' }],
  },
  time: {
    part: 'time',
    ranges: [
      { key: 'd7', label: 'Last 7 days', line: '' },
      { key: 'qw', label: 'This quota week', line: '' },
      { key: 'lqw', label: 'Last quota week', line: '' },
      { key: 'all', label: 'All time', line: '' },
    ],
    quota_weeks: [
      { ...week('2026-11-12T09:00:00Z', '2026-11-19T09:00:00Z', 46), running: true },
      week('2026-11-05T09:00:00Z', '2026-11-12T09:00:00Z', 45),
      week('2026-11-01T09:00:00Z', '2026-11-05T09:00:00Z', null, '2026-11-01'),
    ],
  },
};

const described = (state: string) => describeView(readState(state), WORDS);

test('a view reads what it presents, its time and its measures, each aggregate not its figure’s own after it', () => {
  expect(described('t=all&by=project&m=cost.sum&m=ctx.max&col=none')).toBe('By Project · All time · Cost, Peak context');
  expect(described('t=all&by=model&p=table&m=cost.median&m=r:overhead&col=none')).toBe('Table by Model · All time · Cost (median), Overhead ratio');
  expect(described('t=all&by=project&p=lanes&m=cost.sum&col=none')).toBe('Lanes by Project · All time · Cost');
  expect(described('t=all&by=project&p=time,qweek&m=cost.sum&col=none')).toBe('Over time, by quota week · All time · Cost');
  expect(described('t=all&by=pturn&p=order&m=cost.sum&col=none')).toBe('Pilot turn, in the order sent · All time · Cost');
});

test('a view reads a part’s key where the catalogue has not come yet', () => {
  expect(describeView(readState('t=qw&by=project&m=cost.sum&col=none'), { dimensions: undefined, measures: undefined, time: undefined })).toBe('By project · qw · cost');
});

describe.each([
  { year: 2026, of: (day: string) => day },
  { year: 2027, of: (day: string) => `${day} 2026` },
])('In $year, over days of 2026', ({ year, of }) => {
  beforeEach(() => {
    stopClock(`${year}-11-15T12:00:00Z`);
  });

  test('a view’s time reads its quota weeks by their numbers, a week cut short by its first day, and a range day first', () => {
    expect(described('t=wk,2026-11-12T09%3A00%3A00Z&by=project&m=cost.sum&col=none')).toBe('By Project · Quota week 46 · Cost');
    expect(described('t=wk,2026-11-05T09%3A00%3A00Z,2026-11-12T09%3A00%3A00Z&by=project&m=cost.sum&col=none')).toBe('By Project · Quota weeks 45, 46 · Cost');
    expect(described('t=wk,2026-11-01T09%3A00%3A00Z&by=project&m=cost.sum&col=none')).toBe(`By Project · Quota week of ${of('1 Nov')} · Cost`);
    expect(described('t=c,2026-11-01T08%3A30,2026-11-07&by=project&m=cost.sum&col=none')).toBe(`By Project · ${of('1 Nov')} 08:30 – ${of('7 Nov')} · Cost`);
    expect(described('t=c,2026-11-01,&by=project&m=cost.sum&col=none')).toBe(`By Project · From ${of('1 Nov')} · Cost`);
    expect(described('t=c,,2026-11-07&by=project&m=cost.sum&col=none')).toBe(`By Project · Until ${of('7 Nov')} · Cost`);
  });

  test('a view’s time reads collapsed as this, the last and a picked quota week by its number, a range by its label, a range of one day as that day', () => {
    const time = (state: string) => timeWords(readState(state).time, WORDS);
    expect(time('t=qw&by=project')).toBe('Quota week 46');
    expect(time('t=lqw&by=project')).toBe('Quota week 45');
    expect(time('t=d7&by=project')).toBe('Last 7 days');
    expect(time('t=wk,2026-11-05T09%3A00%3A00Z&by=project')).toBe('Quota week 45');
    expect(time('t=c,2026-11-07,2026-11-13&by=project')).toBe(`${of('7 Nov')} – ${of('13 Nov')}`);
    expect(time('t=c,2026-11-07,2026-11-07&by=project')).toBe(of('7 Nov'));
    expect(time('t=c,2026-11-07T09%3A00,2026-11-07T17%3A00&by=project')).toBe(`${of('7 Nov')} 09:00 – ${of('7 Nov')} 17:00`);
    // The running week cut short, with no Thursday in it.
    const cut: Words = { ...WORDS, time: { ...WORDS.time!, quota_weeks: WORDS.time!.quota_weeks!.slice(2) } };
    expect(timeWords(readState('t=qw&by=project').time, cut)).toBe(`Quota week of ${of('1 Nov')}`);
  });

  test('a value reads its label, a sitting, which has none, the moment it began in the zone, a kind of token, which has none, its code in words, and any other its key', () => {
    const named = (dimension: string, key: string | number | null, label: string | null = null) => valueName(dimension, { key, label }, 'Europe/Amsterdam');
    expect(named('sitting', '2026-10-30T09:46:10Z')).toBe(`${of('30 Oct')} 10:46`);
    expect(named('sitting', null, '(No sitting)')).toBe('(No sitting)');
    expect(['input', 'cache_write', 'cache_read', 'output'].map((kind) => named('token_kind', kind))).toEqual(['Input', 'Cache write', 'Cache read', 'Output']);
    expect(named('model', 'opus')).toBe('opus');
    expect(named('model', 'opus', 'Opus')).toBe('Opus');
  });
});
