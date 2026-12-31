/** What stands in the place of an app that doesn't answer (no-answer.tsx): its title, and that nobody has to do anything. */

import { boxOf } from 'pilot-ui/testing/boxes';
import { expect, test } from 'vitest';
import { render } from 'vitest-browser-react';
import { NoAnswer } from '@/components/shell/no-answer';

test('says which app doesn’t answer, in the middle, and that it is asked again, to a screen reader too', async () => {
  const screen = await render(<NoAnswer title="Harbour" />);
  const said = screen.getByRole('status');
  await expect.element(said.getByRole('heading')).toHaveTextContent('Harbour doesn’t answer');
  await expect.element(said.getByText('Pilot tries again until it does.')).toBeVisible();
  const { x, right } = boxOf(said);
  expect(x).toBe(innerWidth - right);
});
