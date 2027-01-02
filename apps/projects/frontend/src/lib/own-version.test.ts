/** When the page that is open looks for a newer version of the app, and asks to be loaded again for it (`own-version.ts`). */

import { told } from 'pilot-core-frame';
import { advance, stopClock } from 'pilot-ui/testing/clock';
import { expect, test, vi } from 'vitest';
import { watchVersion, type Served } from '@/lib/own-version';

/** A page of the version `red`, whose stream `tell` breaks and brings back, and whose server each answer is the test's to give. */
function opened() {
  stopClock();
  const { tell, ...stream } = told(true);
  const asked: ((served: Served) => void)[] = [];
  const reload = vi.fn();
  watchVersion({ own: 'red', stream, served: () => new Promise((resolve) => asked.push(resolve)), reload });
  const back = () => {
    tell(false);
    tell(true);
  };
  /** The server answers what it was asked last. */
  const answers = async (version: string | null) => {
    asked.at(-1)!({ version });
    await advance(0);
  };
  const isAway = async () => {
    asked.at(-1)!('away');
    await advance(0);
  };
  return { tell, back, asked, answers, isAway, reload };
}

test('It looks as the stream is back, and not before, and asks for the reload where the server has another version', async () => {
  const { tell, asked, answers, reload } = opened();
  tell(false);
  await advance(60_000);
  expect(asked).toHaveLength(0);
  tell(true);
  await answers('blue');
  expect(reload).toHaveBeenCalledOnce();
});

test.each([
  { which: 'its own version', version: 'red' },
  { which: 'no version to say, as a dev server', version: null },
])('A server with $which has nothing loaded again, and is asked no more until the stream is back again', async ({ version }) => {
  const { back, asked, answers, reload } = opened();
  back();
  await answers(version);
  await advance(60_000);
  expect(asked).toHaveLength(1);
  expect(reload).not.toHaveBeenCalled();
  back();
  expect(asked).toHaveLength(2);
});

test('A server that is away is asked again after 1, 2, 4 and then every 5 seconds, until it answers', async () => {
  const { back, asked, isAway, answers, reload } = opened();
  back();
  for (const wait of [1000, 2000, 4000, 5000, 5000]) {
    await isAway();
    const before = asked.length;
    await advance(wait - 1);
    expect(asked).toHaveLength(before);
    await advance(1);
    expect(asked).toHaveLength(before + 1);
  }
  expect(reload).not.toHaveBeenCalled();
  await answers('blue');
  expect(reload).toHaveBeenCalledOnce();
  await advance(60_000);
  expect(asked).toHaveLength(6);
});

test('It asks once for each newer version, however often the stream is back before the reload is done', async () => {
  const { back, answers, reload } = opened();
  for (const version of ['blue', 'blue', 'green', 'green']) {
    back();
    await answers(version);
  }
  expect(reload).toHaveBeenCalledTimes(2);
});

test('An answer from before the stream broke again counts for nothing, and neither does a server that was away then', async () => {
  const { tell, asked, reload } = opened();
  tell(false);
  tell(true);
  tell(false);
  asked[0]!({ version: 'blue' });
  await advance(60_000);
  expect(reload).not.toHaveBeenCalled();
  tell(true);
  asked[1]!('away');
  await advance(500);
  tell(false);
  await advance(60_000);
  expect(asked).toHaveLength(2);
  tell(true);
  expect(asked).toHaveLength(3);
  asked[2]!({ version: 'blue' });
  await advance(0);
  expect(reload).toHaveBeenCalledOnce();
});
