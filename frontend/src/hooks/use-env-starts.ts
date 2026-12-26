/**
 * The Environments popup's Start and Retry (F177.6): each Pilot's one start for a person (F183.1),
 * POST /api/environments/<env_id>/start, which stamps its use and answers once KubeCoder has
 * accepted the start, at once for one found running. Until then the start is pending, a mark of the
 * browser's kept here (`useStarts()`) and not in the popup, so that it goes on if the popup closes
 * and shows again as it opens: a stopped row's icon a loader turning in grey and no second Start
 * offered, KubeCoder's list marking Start alone, so that a Retry waiting keeps the error's icon and
 * Retry. A start KubeCoder has not accepted within the route's wait, `waiting`, stays pending until
 * its end, `environment_start_ended`, listened for before the ask since it may come before the
 * answer; a stream that comes up again while one waits asks again, which joins the start or answers
 * the end it missed. A start that fails before KubeCoder accepted it is a toast in KubeCoder's
 * words, "Could not start <name> — <cause>" (F177.12); one that fails after, an environment settling
 * in error, is its row's to show. Its form events are `envs.start`'s and `envs.retry`'s: `success`
 * once KubeCoder accepted it, `error` for a failure before that.
 */

import { useCallback, useEffect, useSyncExternalStore } from 'react';
import { useSseContext } from '@/contexts/sse-context';
import { useToast } from '@/hooks/use-toast';
import { usePostEnvironmentsStartByEnvId, type PersonStartSchema_ccd2dc9 } from '@/lib/api/generated/hooks';
import { labelOf, type FleetEnvironment } from '@/lib/fleet';
import { trackFormError, trackFormSubmit, trackFormSuccess } from '@/lib/test/form-instrumentation';

/** The server's event of a start's end, the route's answer's shape. */
const ENDED = 'environment_start_ended';

type PersonStart = PersonStartSchema_ccd2dc9;
type Post = (envId: string) => Promise<PersonStart>;

/** The two presses that start: Start on a stopped environment, Retry on one in error. */
export type StartVerb = 'start' | 'retry';

interface Pending {
  /** Asks again, once an answer has said the start waits on KubeCoder; null until one has. */
  again: ((post: Post) => void) | null;
}

let pending: ReadonlyMap<string, Pending> = new Map();
const listeners = new Set<() => void>();

const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
};

const set = (next: ReadonlyMap<string, Pending>) => {
  pending = next;
  for (const listener of listeners) listener();
};

/** A failure's cause: the controller's title and detail, "<title> — <detail>", else its reason, else "Failed". */
export const causeOf = ({ title, detail, reason }: PersonStart): string => (title === null ? (reason ?? 'Failed') : detail === null ? title : `${title} — ${detail}`);

/** KubeCoder accepted the start: it came up, is under way, or came to rest after its bring-up, which a failure's status says. */
const acceptedBy = (outcome: PersonStart): boolean => outcome.state !== 'failed' || outcome.status !== null;

export interface EnvStarts {
  /** Whether a Start or a Retry of the environment waits on KubeCoder's answer. */
  starting: (envId: string) => boolean;
  /** Starts the environment as `verb`'s press, `onAccepted` once KubeCoder has accepted it. */
  start: (environment: FleetEnvironment, verb: StartVerb, onAccepted: () => void) => void;
}

export function useEnvStarts(): EnvStarts {
  const { isConnected, addEventListener } = useSseContext();
  const { mutateAsync } = usePostEnvironmentsStartByEnvId();
  const post = useCallback<Post>((envId) => mutateAsync({ path: { env_id: envId } }), [mutateAsync]);
  return useStarts({ connected: isConnected, post, onEnded: (heard) => addEventListener(ENDED, (data) => heard(data as PersonStart)) });
}

interface StartsProps {
  /** The stream that tells of a start's end is up. */
  connected: boolean;
  /** Asks for the environment's start, or joins the one under way, and answers how it stands. The same function from draw to draw: a new one asks again for each start that waits. */
  post: Post;
  /** Hears each start's end, any environment's, until the function it returns is called. */
  onEnded: (heard: (outcome: PersonStart) => void) => () => void;
}

/** The starts under way, one set for the page, and the press that adds one. */
export function useStarts({ connected, post, onEnded }: StartsProps): EnvStarts {
  const { showError } = useToast();
  const now = useSyncExternalStore(subscribe, () => pending);

  // A stream that came up again may have missed an end.
  useEffect(() => {
    if (!connected) return;
    for (const start of pending.values()) start.again?.(post);
  }, [connected, post]);

  const start = (environment: FleetEnvironment, verb: StartVerb, onAccepted: () => void) => {
    const envId = environment.env_id;
    const form = `envs.${verb}`;
    const fields = { env: envId };
    const own: Pending = { again: null };
    set(new Map(pending).set(envId, own));
    let ended = false;
    // Whether an answer has said the start waits, its end then the event's; an end heard before
    // that waits for the answer.
    let waits = false;
    let heard: PersonStart | null = null;

    const end = (outcome: PersonStart | null) => {
      if (ended) return;
      ended = true;
      off();
      const next = new Map(pending);
      next.delete(envId);
      set(next);
      if (outcome === null) return;
      if (acceptedBy(outcome)) {
        trackFormSuccess(form, fields);
        onAccepted();
        return;
      }
      trackFormError(form, fields);
      showError(`Could not ${verb} ${labelOf(environment)} — ${causeOf(outcome)}`);
    };
    const off = onEnded((outcome) => {
      if (outcome.env_id !== envId) return;
      if (waits) end(outcome);
      else heard = outcome;
    });
    const ask = (send: Post) => {
      send(envId).then(
        (answer) => {
          if (answer.state !== 'waiting') {
            end(answer);
            return;
          }
          waits = true;
          own.again = ask;
          if (heard !== null) end(heard);
        },
        () => {
          trackFormError(form, fields);
          end(null);
        },
      );
    };
    trackFormSubmit(form, fields);
    ask(post);
  };

  return { starting: (envId) => now.has(envId), start };
}
