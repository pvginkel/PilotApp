import { useState } from 'react';
import { expect, test } from 'vitest';
import { render } from 'vitest-browser-react';
import { held } from './held';

/** A button that waits for its write. */
function Save({ write }: { write: () => Promise<void> }) {
  const [said, setSaid] = useState('Save');
  const save = () => {
    setSaid('Saving');
    write().then(() => setSaid('Saved'), (reason: Error) => setSaid(reason.message));
  };
  return <button type="button" onClick={save}>{said}</button>;
}

test.each([
  { settles: 'resolves', settle: (write: ReturnType<typeof held>) => write.resolve(), says: 'Saved' },
  { settles: 'rejects', settle: (write: ReturnType<typeof held>) => write.reject(new Error('Refused')), says: 'Refused' },
])('a write waits until the test $settles it', async ({ settle, says }) => {
  const write = held();
  const save = (await render(<Save write={() => write.promise} />)).getByRole('button');
  await save.click();
  await expect.element(save).toHaveTextContent('Saving');
  settle(write);
  await expect.element(save).toHaveTextContent(says);
});

/** What a write that a test left held has done by the next one. */
let left = 'held';

test('a write may be held still as its test ends', () => {
  void held().promise.then(() => (left = 'let go'));
  expect(left).toBe('held');
});

test('and was let go there', () => {
  expect(left).toBe('let go');
});
