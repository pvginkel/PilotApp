/**
 * This page's calls to today's app, which are all that it asks of an app beside Core but for the button of a condition:
 * the usage ring's, which is Agents', whose API is today's app's until there is an Agents; the person's switch *Join
 * projects started on my behalf*; and this browser's notifications. They go by the types of that app's API
 * (projects-api.json), so that a change of it fails this page's type check.
 *
 * The page stands without what it can't read here. Where that app doesn't answer, each read is made again until it does,
 * since nobody tells that it is back. A read says nothing of the connection's speed either, which the page has its own
 * calls for, while a press does, as the button of a condition.
 */

import createClient from 'openapi-fetch';
import { toApiError } from '@/lib/api/api-error';
import { appFetch, signIn } from '@/lib/api/fetch-extensions';
import { WRITES_PASS_OVER } from '@/lib/api/generated/hooks';
import type { paths } from '@/lib/api/generated/projects-api';
import { queryClient } from '@/lib/query-client';
import { trackFormError, trackFormSubmit, trackFormSuccess } from '@/lib/test/form-instrumentation';

export type { components } from '@/lib/api/generated/projects-api';

export const projects = createClient<paths>({
  baseUrl: '',
  fetch: (request) => (request.method === 'GET' ? signIn.calls.send(request) : appFetch(request)),
});

/** What the app answers a call with. One that fails is thrown with its status. */
export async function answerOf<Answer>(call: Promise<{ data?: Answer; error?: unknown; response: Response }>): Promise<Answer> {
  const { data, error, response } = await call;
  if (data === undefined) throw toApiError(error, response.status);
  return data;
}

/** A write, with the events of the tests' form `form`, `fields` what they name it by. */
export async function written(form: string, fields: Record<string, unknown>, write: () => Promise<unknown>): Promise<void> {
  trackFormSubmit(form, fields);
  try {
    await write();
  } catch (error) {
    trackFormError(form, fields);
    throw error;
  }
  trackFormSuccess(form, fields);
}

/** How long after a read that the app didn't answer it is made again, in milliseconds. */
const AGAIN_AFTER = 5_000;

/** Whether the app itself turned the call down, which it would do again. */
const isRefusal = (error: unknown): boolean => {
  const { status } = error as { status?: number };
  return status !== undefined && status >= 400 && status < 500;
};

// What the keys of every such read begin with. The ring's library has its own.
for (const queryKey of [['projects'], ['agents']]) {
  queryClient.setQueryDefaults(queryKey, {
    retry: false,
    refetchInterval: ({ state: { error } }) => (error !== null && !isRefusal(error) ? AGAIN_AFTER : false),
    meta: { [WRITES_PASS_OVER]: true },
  });
}
