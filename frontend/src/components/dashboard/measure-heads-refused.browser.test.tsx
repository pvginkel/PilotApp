/** What the By refuses of the measures (measure-heads.tsx; F163.5): said over the chart, with the measure's name and the server's reason, its heading marked and its column with no figure. */

import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { ViewOn } from '@/testing/dash';
import { answered, answerOf, headsOf, row } from '@/testing/dashboard';
import { mount } from '@/testing/mount';

test('a measure the By refuses is named over the chart with why', async () => {
  const refused = 'turns is a figure of Pilot turns, which have no call';
  const answer = answerOf([answered('cost.sum', 'Cost'), answered('turns.count', 'Pilot turns', { format: 'count', aggregate: 'count', refused })], [row('c1', 'Call 1', [1.05, null]), row('c2', 'Call 2', [0.24, null])], {
    by: { key: 'call', label: 'Call', group: 'part' },
  });
  const heads = headsOf(answer);
  const screen = await mount(<ViewOn state={heads.state} answer={answer} heads={heads} />);

  await expect.element(screen.getByTestId('dashboard.refused')).toHaveTextContent('Call refuses Pilot turns: turns is a figure of Pilot turns, which have no call.');
  await expect.element(screen.getByTestId('dashboard.measure').filter({ has: page.getByText('Pilot turns', { exact: true }) })).toHaveClass('refused');
  await expect.element(screen.getByTestId('dashboard.row').first().getByTestId('dashboard.row.value').last()).toHaveTextContent('–');
});
