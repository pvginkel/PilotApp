/** Which reads the banner is given (use-dashboard-view.ts, `useReadFailures`; F160.8): one that a pane makes stands there while its pane does, beside the rows'. */

import { expect, test, vi } from 'vitest';
import { Banner } from '@/components/dashboard/banner';
import { ReadFailures, useFailureStands, useReadFailures, type Failure } from '@/hooks/use-dashboard-view';
import { InDash } from '@/testing/dash';
import { mount } from '@/testing/mount';

/** What reads for itself in a pane, its read refused. */
function Pane({ failure }: { failure: Failure }) {
  useFailureStands(failure);
  return null;
}

/** The banner over the view, whose rows were refused, and its pane where one is open. */
function Screen({ rows, pane }: { rows: Failure; pane: Failure | null }) {
  const { reads, stand } = useReadFailures();
  return (
    <ReadFailures.Provider value={stand}>
      <InDash>
        <Banner failures={[rows, ...reads]} onClose={vi.fn()} />
        {pane !== null && <Pane failure={pane} />}
      </InDash>
    </ReadFailures.Provider>
  );
}

test('a pane’s refusal leaves the banner as the pane closes, the rows’ refusal standing there with its Retry', async () => {
  const [rowsAgain, paneAgain] = [vi.fn(), vi.fn()];
  const rows = { error: new Error('The rows ran past the timeout'), at: 1, retry: rowsAgain };
  const screen = await mount(<Screen rows={rows} pane={null} />);
  const text = screen.getByTestId('dashboard.banner.text');
  await expect.element(text).toHaveTextContent('The rows ran past the timeout');

  await screen.rerender(<Screen rows={rows} pane={{ error: new Error('The values ran past the timeout'), at: 2, retry: paneAgain }} />);
  await expect.element(text).toHaveTextContent('The values ran past the timeout');
  await screen.rerender(<Screen rows={rows} pane={null} />);

  await expect.element(text).toHaveTextContent('The rows ran past the timeout');
  await screen.getByTestId('dashboard.banner.retry').click();
  expect(rowsAgain).toHaveBeenCalledOnce();
  expect(paneAgain).not.toHaveBeenCalled();
  await expect.element(screen.getByTestId('dashboard.banner')).not.toBeInTheDocument();
});
