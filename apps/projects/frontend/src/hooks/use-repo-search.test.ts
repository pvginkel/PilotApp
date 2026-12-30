/**
 * When Create reads its repositories (F177.10): the recent ones at once, a search once the keys
 * stop, the whole text in one read; an answer later typing overtook dropped, a failed one handed on
 * in the controller's words, and a read under way as a repository is pressed answering nothing. What
 * is listed of an answer is env-create.browser.test.tsx's, and the reads on KubeCoder are
 * tests/chats/popup-create.spec.ts's.
 */

import { expect, test, vi } from 'vitest';
import { searcher } from '@/hooks/use-repo-search';
import { advance, stopClock } from 'pilot-ui/testing/clock';
import { held } from 'pilot-ui/testing/held';

type Ask = Parameters<typeof searcher>[0];

const [ALPHA, ALPINE, ALBUM, RECENT] = ['example/Alpha', 'example/Alpine', 'example/Album', 'example/Recent'];

const found = (repositories: string[]) => ({ repositories, reason: null, detail: null });

/** Create's search opened, its recent ones answered, over a stopped clock: each read after them is `ask`'s to answer. */
async function opened() {
  stopClock();
  const ask = vi.fn<Ask>().mockResolvedValueOnce(found([RECENT]));
  const [answer, fail] = [vi.fn(), vi.fn()];
  const search = searcher(ask, answer, fail);
  search.start();
  // The recent ones wait for no key.
  expect(ask.mock.calls).toEqual([['']]);
  await advance(0);
  expect(answer.mock.calls).toEqual([[{ query: '', ...found([RECENT]) }]]);
  return { ask, answer, fail, search };
}

test('the search is read a quarter of a second after the last key, the whole text in one read, trimmed; a blank text reads the recent ones again', async () => {
  const { ask, answer, search } = await opened();
  ask.mockResolvedValueOnce(found([ALPHA, ALPINE])).mockResolvedValueOnce(found([RECENT]));
  for (const text of ['  exam', '  example', '  example al', '  example alp  ']) {
    search.query(text);
    await advance(249);
  }
  expect(ask).toHaveBeenCalledTimes(1);
  await advance(1);
  expect(ask.mock.calls.slice(1)).toEqual([['example alp']]);
  expect(answer).toHaveBeenLastCalledWith({ query: 'example alp', ...found([ALPHA, ALPINE]) });

  search.query(' ');
  await advance(250);
  expect(ask.mock.calls.slice(2)).toEqual([['']]);
  expect(answer).toHaveBeenLastCalledWith({ query: '', ...found([RECENT]) });
});

test('the last answer stands while a read runs, and one that later typing overtook is dropped', async () => {
  const { ask, answer, fail, search } = await opened();
  const [overtaken, later] = [held(), held()];
  ask.mockReturnValueOnce(overtaken.promise.then(() => found([ALBUM]))).mockReturnValueOnce(later.promise.then(() => found([ALPHA, ALPINE])));

  search.query('example alb');
  await advance(250);
  expect(ask).toHaveBeenLastCalledWith('example alb');
  search.query('example alp');
  await advance(250);
  expect(ask).toHaveBeenLastCalledWith('example alp');
  // Neither has answered: the recent ones stand.
  expect(answer).toHaveBeenCalledTimes(1);

  later.resolve();
  await advance(0);
  expect(answer.mock.calls.slice(1)).toEqual([[{ query: 'example alp', ...found([ALPHA, ALPINE]) }]]);
  overtaken.resolve();
  await advance(0);
  expect(answer).toHaveBeenCalledTimes(2);
  expect(ask).toHaveBeenCalledTimes(3);
  expect(fail).not.toHaveBeenCalled();
});

test('a read that failed answers with the controller’s words', async () => {
  const { ask, answer, search } = await opened();
  const failed = { repositories: null, reason: 'GitHub could not be reached', detail: 'no whitelisted namespace could be enumerated' };
  ask.mockResolvedValueOnce(failed);
  search.query('example');
  await advance(250);
  expect(answer.mock.calls.slice(1)).toEqual([[{ query: 'example', ...failed }]]);
});

test('a repository pressed ends the search: a read under way answers nothing', async () => {
  const { ask, answer, fail, search } = await opened();
  const read = held();
  ask.mockReturnValueOnce(read.promise.then(() => found([ALPHA])));
  search.query('example al');
  await advance(250);
  expect(ask).toHaveBeenLastCalledWith('example al');

  search.end();
  read.resolve();
  await advance(0);
  expect(answer).toHaveBeenCalledTimes(1);
  expect(fail).not.toHaveBeenCalled();
});
