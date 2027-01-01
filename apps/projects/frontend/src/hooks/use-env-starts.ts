/**
 * The Environments popup's Start and Retry (F177.6): each Pilot's one start for a person (F183.1),
 * POST /api/projects/ui/environments/<env_id>/start, which stamps its use and answers once KubeCoder
 * has accepted the start, at once for one found running. Until then the start is pending, a mark of
 * the browser's kept here (`useStarts()`) and not in the popup, so that it goes on if the popup
 * closes and shows again as it opens: a stopped row's icon a loader turning in grey and no second
 * Start offered, KubeCoder's list marking Start alone, so that a Retry waiting keeps the error's
 * icon and Retry. A start KubeCoder has not accepted within the route's wait, `waiting`, stays
 * pending until its end, `environment_start_ended`, which each start hears for itself until then. It is
 * asked for once it would hear that, since the end may come before the answer, and at once while the
 * stream is broken; the stream's return (`channels.ts`) asks again for one that waits, which joins the
 * start or answers the end it missed. A start that fails before KubeCoder accepted it is a toast in
 * KubeCoder's words, "Could not start <name> — <cause>" (F177.12); one that fails after, an
 * environment settling in error, is its row's to show. Its form events are `envs.start`'s and
 * `envs.retry`'s: `success` once KubeCoder accepted it, `error` for a failure before that.
 */

import { useSyncExternalStore } from 'react';
import { causeOf } from '@/hooks/use-env-acts';
import { useToast } from '@/hooks/use-toast';
import { usePostEnvironmentsStartByEnvId, type PersonStartSchema_ccd2dc9 } from '@/lib/api/generated/hooks';
import { ENVIRONMENTS } from '@/lib/channel-names';
import { follow } from '@/lib/channels';
import { labelOf, type FleetEnvironment } from '@/lib/fleet';
import { frame } from '@/lib/frame';
import { trackFormError, trackFormSubmit, trackFormSuccess } from '@/lib/test/form-instrumentation';

type PersonStart = PersonStartSchema_ccd2dc9;
type Post = (envId: string) => Promise<PersonStart>;

/** The two presses that start: Start on a stopped environment, Retry on one in error. */
export type StartVerb = 'start' | 'retry';

/** The environments whose start waits on KubeCoder. */
let pending: ReadonlySet<string> = new Set();
const listeners = new Set<() => void>();

const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
};

const set = (next: ReadonlySet<string>) => {
  pending = next;
  for (const listener of listeners) listener();
};

/** KubeCoder accepted the start: it came up, is under way, or came to rest after its bring-up, which a failure's status says. */
const acceptedBy = (outcome: PersonStart): boolean => outcome.state !== 'failed' || outcome.status !== null;

export interface EnvStarts {
  /** Whether a Start or a Retry of the environment waits on KubeCoder's answer. */
  starting: (envId: string) => boolean;
  /** Starts the environment as `verb`'s press, `onAccepted` once KubeCoder has accepted it. */
  start: (environment: FleetEnvironment, verb: StartVerb, onAccepted: () => void) => void;
}

export function useEnvStarts(): EnvStarts {
  const { mutateAsync } = usePostEnvironmentsStartByEnvId();
  return useStarts({
    post: (envId) => mutateAsync({ path: { env_id: envId } }),
    onEnds: (heard, live) => follow([ENVIRONMENTS], { hears: { environment_start_ended: (outcome) => heard(outcome as PersonStart) }, live }),
    streams: () => frame().stream.read(),
  });
}

interface StartsProps {
  /** Asks for the environment's start, or joins the one under way, and answers how it stands. */
  post: Post;
  /** Hears each start's end, any environment's, until the function it returns is called; `live` as it does from then on, and each time it does again. */
  onEnds: (heard: (outcome: PersonStart) => void, live: () => void) => () => void;
  /** Whether the stream that tells of a start's end stands. */
  streams: () => boolean;
}

/** The starts under way, one set for the page, and the press that adds one. */
export function useStarts({ post, onEnds, streams }: StartsProps): EnvStarts {
  const { showError } = useToast();
  const now = useSyncExternalStore(subscribe, () => pending);

  const start = (environment: FleetEnvironment, verb: StartVerb, onAccepted: () => void) => {
    const envId = environment.env_id;
    const form = `envs.${verb}`;
    const fields = { env: envId };
    set(new Set(pending).add(envId));
    let ended = false;
    // Whether an answer has said the start waits, its end then the event's; an end heard before
    // that waits for the answer.
    let waits = false;
    let heard: PersonStart | null = null;

    const end = (outcome: PersonStart | null) => {
      if (ended) return;
      ended = true;
      off();
      const next = new Set(pending);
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
    const ask = () => {
      post(envId).then(
        (answer) => {
          if (answer.state !== 'waiting') {
            end(answer);
            return;
          }
          waits = true;
          if (heard !== null) end(heard);
        },
        () => {
          trackFormError(form, fields);
          end(null);
        },
      );
    };
    trackFormSubmit(form, fields);
    const off = onEnds(
      (outcome) => {
        if (outcome.env_id !== envId) return;
        if (waits) end(outcome);
        else heard = outcome;
      },
      ask,
    );
    if (!streams()) ask();
  };

  return { starting: (envId) => now.has(envId), start };
}
