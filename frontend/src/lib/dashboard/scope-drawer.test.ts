/** What the items' drawer's head names, off the view's state (F165.1): the row it lists and the item opened in it. */

import { describe, expect, test } from 'vitest';
import { drawerNamed } from '@/lib/dashboard/scope';
import { readState } from '@/lib/dashboard/state';

describe('The drawer’s moves', () => {
  const view = 't=all&by=project&m=cost.sum&col=none';

  test('have its head name the row, a value of the By or over time of the grain, and the item, an event by its kind, looked up in the view’s time; nothing while it is closed', () => {
    const named = (state: string) => drawerNamed(readState(state)).map(({ dimension, value }) => [dimension, value]);
    expect(named(`${view}&d=items&sel=p1&it=psession,s1`)).toEqual([
      ['project', 'p1'],
      ['psession', 's1'],
    ]);
    expect(named('t=all&by=project&p=time,day&m=cost.sum&col=none&d=items&sel=2026-11-12')).toEqual([['day', '2026-11-12']]);
    expect(named('t=all&by=psession&p=order&m=cost.sum&col=none&d=items&sel=s1')).toEqual([['psession', 's1']]);
    expect(named(`${view}&d=items&it=event,api_error%3A5`)).toEqual([['event_kind', 'api_error']]);
    expect(named(`${view}&d=items`)).toEqual([]);
    expect(named(`${view}&sel=p1&it=psession,s1`)).toEqual([]);
    expect(drawerNamed(readState(`${view}&dr=errand:e1@errand&d=items&sel=p1`))[0].scope).toBe(view);
  });
});
