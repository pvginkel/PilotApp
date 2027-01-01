/** When a part that follows channels is told that it misses nothing (`following.ts`). */

import { told } from 'pilot-core-frame';
import { expect, test } from 'vitest';
import { followOn, type Hears } from '@/lib/following';

/** A promise that the test settles. */
function awaited() {
  let settle!: () => void;
  const promise = new Promise<void>((resolve) => (settle = resolve));
  return { promise, settle };
}

/** Lets what has settled be acted on. */
const settled = () => new Promise((resolve) => setTimeout(resolve, 0));

/** Two channels followed on a stream that `stands` or not, what the part is told in order; each `there` says that Core has one. */
function followed({ stands = true }: { stands?: boolean } = {}) {
  const { tell, ...stream } = told(stands);
  const asked = new Map<string, { hears: Hears; there: () => void }>();
  const stopped: string[] = [];
  const answers: (() => void)[] = [];
  const said: string[] = [];
  const follow = followOn({
    stream,
    listen: (channel, hears) => {
      const { promise, settle } = awaited();
      asked.set(channel, { hears, there: settle });
      return { ready: promise, stop: () => void stopped.push(channel) };
    },
    answers: () => {
      const { promise, settle } = awaited();
      answers.push(settle);
      return promise;
    },
  });
  const unfollow = follow(['lake', 'tent'], {
    hears: { rose: (data) => void said.push(`rose ${String(data)}`) },
    live: (back) => void said.push(back ? 'back' : 'live'),
    lost: () => void said.push('lost'),
  });
  return { tell, asked, stopped, answers, said, unfollow, there: () => asked.forEach(({ there }) => there()) };
}

test('It is live once Core has every channel, and what comes before that is heard already', async () => {
  const { asked, said, answers } = followed();
  asked.get('lake')!.hears.rose!(1);
  asked.get('lake')!.there();
  await settled();
  expect(said).toEqual(['rose 1']);

  asked.get('tent')!.there();
  await settled();
  expect(said).toEqual(['rose 1', 'live']);
  expect(answers).toEqual([]);
});

test('A stream that broke is back once it stands again and the server answers', async () => {
  const { tell, there, said, answers } = followed();
  there();
  await settled();
  tell(false);
  tell(true);
  await settled();
  expect(said).toEqual(['live', 'lost']);

  answers[0]!();
  await settled();
  expect(said).toEqual(['live', 'lost', 'back']);
});

test('One that broke again before the server answered is back once, when it answers after that', async () => {
  const { tell, there, said, answers } = followed();
  there();
  await settled();
  tell(false);
  tell(true);
  tell(false);
  answers[0]!();
  await settled();
  expect(said).toEqual(['live', 'lost', 'lost']);

  tell(true);
  answers[1]!();
  await settled();
  expect(said).toEqual(['live', 'lost', 'lost', 'back']);
});

for (const first of ['the stream', 'the channels'] as const) {
  test(`Followed while the stream is broken, it is back once, where ${first} came first`, async () => {
    const { tell, there, said, answers } = followed({ stands: false });
    await settled();
    expect(said).toEqual([]);
    const steps = [() => tell(true), there];
    for (const step of first === 'the stream' ? steps : steps.reverse()) {
      step();
      await settled();
    }
    expect(answers).toHaveLength(1);
    answers[0]!();
    await settled();
    expect(said).toEqual(['back']);
  });
}

test('Followed no longer, it is told nothing more, and each channel is stopped', async () => {
  const { tell, there, said, stopped, unfollow } = followed();
  unfollow();
  there();
  tell(false);
  tell(true);
  await settled();
  expect(said).toEqual([]);
  expect(stopped).toEqual(['lake', 'tent']);
});
