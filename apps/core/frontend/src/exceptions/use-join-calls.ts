/**
 * The person's switch *Join projects started on my behalf* (F134.2), which today's app has, on every browser of theirs.
 * A turn waits until it is read again. Its form's events are `people.join-calls`'s.
 */

import { useMutation, useQuery } from '@tanstack/react-query';
import { answerOf, projects, written } from '@/exceptions/projects-client';
import { queryClient } from '@/lib/query-client';

const ADDRESS = '/api/projects/ui/people/self/join-calls';
const KEY = ['projects', 'join-calls'];

export interface JoinCalls {
  /** Null until it is read. */
  on: boolean | null;
  /** Settles once it is read again, or the app has refused, which the query client toasts. */
  onTurn: (on: boolean) => Promise<void>;
}

export function useJoinCalls(): JoinCalls {
  const { data } = useQuery({ queryKey: KEY, queryFn: () => answerOf(projects.GET(ADDRESS)) });
  const { mutateAsync } = useMutation({
    mutationFn: (join_calls: boolean) =>
      written('people.join-calls', { join_calls }, async () => {
        await answerOf(projects.PUT(ADDRESS, { body: { join_calls } }));
        await queryClient.invalidateQueries({ queryKey: KEY });
      }),
  });
  return { on: data?.join_calls ?? null, onTurn: (on) => mutateAsync(on).catch(() => undefined) };
}
