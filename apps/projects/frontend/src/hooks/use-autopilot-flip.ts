/**
 * Auto pilot's flip, which the head's switch and a phone's menu row both press (F4.5): each flip a
 * transition on the record by the person, when they flip it (F4.1), a press that writes, one at a
 * time across the app (pilot-ui's use-press.ts). Turning it on while confirmations it would have taken are
 * open asks first, in a dialog whose answer turns it on (F4.2, `autopilot-dialog.tsx`). A refused
 * flip reads the project's head again, and where the project already stands as the flip asked, as
 * after a flip from a page left stale, the flip is answered as done and nothing is toasted; any
 * other refusal is the flip's error, which the query client's handler toasts. The press and its
 * question (`useFlipPress`) take the write as a call of their own.
 */

import { useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { usePress } from 'pilot-ui';
import { told } from '@/hooks/use-item-writes';
import type { ProjectHead } from '@/hooks/use-projects';
import { toApiError } from '@/lib/api/api-error';
import { api } from '@/lib/api/client';
import { READ_AFTER_A_WRITE, SENDER } from '@/lib/api/generated/hooks';
import { trackFormError, trackFormSubmit, trackFormSuccess } from '@/lib/test/form-instrumentation';

const FORM = 'project.autopilot';

interface Flip {
  kind: 'autopilot_on' | 'autopilot_off';
  /** The switch's dialog's Yes (F4.2). */
  answer_confirmations?: boolean;
}

/** What the dialog asks while it stands. */
export interface AutopilotQuestion {
  /** The open confirmations the switch would answer: the head's `autopilot_may_take`. */
  count: number;
  /** The answer on its way, whether it answers the confirmations: nothing closes the dialog but its answer; null while none is. */
  answering: boolean | null;
  /** Turns auto pilot on, answering the confirmations or not. */
  onAnswer: (answerConfirmations: boolean) => void;
}

export interface AutopilotFlip {
  on: boolean;
  /** A flip is on its way: until it lands, a press does nothing. */
  pending: boolean;
  /** The next press opens the dialog, turning nothing yet. */
  asksFirst: boolean;
  /** The switch's press. */
  toggle: () => void;
  /** The dialog's, while it stands. */
  question: AutopilotQuestion | null;
}

/** Auto pilot as the flip asked, and after the dialog's Yes no confirmation left that it would take. */
const standsAsAsked = (head: ProjectHead, { kind, answer_confirmations }: Flip) =>
  head.autopilot === (kind === 'autopilot_on') && !(answer_confirmations && head.autopilot_may_take > 0);

export function useAutopilotFlip(project: ProjectHead): AutopilotFlip {
  const { mutateAsync } = useFlip(project.id);
  return useFlipPress(project, (flip) => mutateAsync(flip).finally(told));
}

/**
 * The press and what it asks first. `onFlip` writes a flip, and answers once the screens show what
 * it changed, or is refused, which the query client has toasted by then: until it settles, a second
 * flip would ask for the same change.
 */
export function useFlipPress(project: ProjectHead, onFlip: (flip: Flip) => Promise<void>): AutopilotFlip {
  const press = usePress();
  const [asking, setAsking] = useState(false);
  // The dialog asks only while auto pilot is off on an open, unarchived project: turned on,
  // finished or archived by another session, the server refuses each of its answers.
  if (asking && (project.autopilot || project.state === 'finished' || project.archived)) setAsking(false);
  const send = (kind: Flip['kind'], answerConfirmations = false) => {
    press.run(() => {
      const fields = { kind, answer_confirmations: answerConfirmations };
      trackFormSubmit(FORM, fields);
      return onFlip(answerConfirmations ? fields : { kind }).then(
        () => {
          trackFormSuccess(FORM, fields);
          setAsking(false);
        },
        () => trackFormError(FORM, fields),
      );
    }, String(answerConfirmations));
  };
  const pending = press.held !== null;
  // Which of the dialog's answers is on its way: Yes, answering the confirmations, or No.
  const answering = press.held === null ? null : press.held === 'true';
  const asksFirst = !pending && !project.autopilot && project.autopilot_may_take > 0;
  const toggle = () => {
    if (pending) return;
    if (asksFirst) setAsking(true);
    else send(project.autopilot ? 'autopilot_off' : 'autopilot_on');
  };
  return {
    on: project.autopilot,
    pending,
    asksFirst,
    toggle,
    question: asking
      ? { count: project.autopilot_may_take, answering, onAnswer: (answerConfirmations) => send('autopilot_on', answerConfirmations) }
      : null,
  };
}

function useFlip(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (flip: Flip) => {
      const { error, response } = await api.POST('/api/projects/ui/projects/{project_id}/transitions', {
        params: { path: { project_id: projectId } },
        body: flip,
        headers: { 'X-Sender': SENDER },
      });
      if (!error) return;
      const head = ['getProjectsByProjectId', { path: { project_id: projectId } }];
      await queryClient.refetchQueries({ queryKey: head, exact: true });
      // The switch is drawn from the head as read.
      if (standsAsAsked(queryClient.getQueryData<ProjectHead>(head)!, flip)) return;
      throw toApiError(error, response.status);
    },
    // The flip stays pending until the queries a write reads again are read, the head included:
    // until then, a second flip would ask for the same change.
    onSuccess: () => queryClient.invalidateQueries(READ_AFTER_A_WRITE),
  });
}
