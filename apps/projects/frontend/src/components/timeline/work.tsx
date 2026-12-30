/**
 * An open work item on the timeline (F26): a session Pilot started, updated in place as the
 * server's `work_moved` carries it (F80.2). Its head has the env chip once its start has one, the
 * environment's name in words that go nowhere, its full name their tooltip; on a phone none up to
 * 600 px wide, its name from 600 px (F26.1); a pulse while its run is under way, from its start, and
 * the running time, "17m", 4 px from it once its run began (F26.1, F12), the tile's one motion, its
 * line standing still (D167); after the time, the badge of the time it still takes (F156.8), on a
 * line of its own under the head where its row would cut it, on a phone as off one; then Session log
 * and Stop as icons, their names their tooltips, after the head's link icon and Discuss (F26.8,
 * F187.2). Under its title is its one line
 * (F26.2): the server's own words while its session comes up, or comes back while its environment
 * restarts; the call it runs alone, "Reading …/chat/tools.ts", Thinking or Writing alone, the
 * sub-agent it waits for and that one's description, while it runs; why the gate holds its start;
 * "Stopped · <time>" with the cause of a stop made elsewhere, or a usage halt's hard stop's
 * "Stopped at the week’s limit · <time>" and its like (F135.6); the error a failed start or a turn
 * ended in error left, shown as a stopped one is (F125); what holds the nudge owed to a run whose turn ended on
 * a `halted:` line, as a held start's reason, "Halted at the week’s limit", "Paused" (F135.3,
 * F141.3), or the reset or the next try that a run a usage limit cut off waits for, "Waiting for the
 * usage limit’s reset · 11:00" (D381). Session log, in every state, opens the session's records in the overlay (F26.3, F69).
 * Stop, while it runs, starts or is held, or idle with its nudge owed (D169), asks first in the
 * app's one question under its icon, its act Stop (F67.1; pilot-ui's ask.tsx); Resume, in the row under the line once it stopped or failed, carries it on (F67), disabled while the
 * project is archived, as its head's switch is (D012). Close stands beside every Resume, a stopped item's or a failed one's: it closes
 * the item for good, cancelled by the person, and asks first in the one question under it, its act Close for good; closed, the item's line stands for it under the
 * cancelled mark (item.tsx). A worker's run whose turn ended while a document of its conversation is open, which the
 * timeline says it takes (`waiting_on_documents`), has that Close on its done line, among the line's actions, an icon
 * named Close, kept on a phone as Undo is; it asks in the same question, its act's words its own, that answering
 * the run's documents no longer carries it on, and once it lands the focus is on the line's title, the line under the cancelled mark. Pilot's own work, the setup, the one job
 * drawn here (every other shows on the item it follows from, job.tsx), has no env chip and no Stop
 * or Resume (F26.3, F59.1), and Retry where Resume is once it stopped or failed, asking first in
 * the same question, its act Retry: a fresh job for the same trigger at the project's next place,
 * disabled while the project is archived. Retried, it
 * is drawn here no more: its line stands for it (item.tsx, F26.4). The row leads with the progress button once its run published its steps,
 * the plan's donut and the first step in progress, opening their list (F145.2, F145.3), until the
 * list is emptied; a job publishes none. A tile with nothing for the row has no row. Once this
 * browser's Stop or Resume swaps the two, the keyboard focus on the button that went goes to the
 * other, Resume or Stop's icon, and once its Retry or its Close lands, to the line that takes the tile's place
 * (item.tsx); a swap another browser's act made moves no focus, and a refused act gives it back to
 * the button pressed, Resume, or the question's Stop, Close for good or Retry. Stop's act's words tell a running item that its turn
 * ends where it is, and no other (status-labels.ts).
 */

import { useCallback, useLayoutEffect, useRef, useState } from 'react';
import { Link } from '@tanstack/react-router';
import { CircleAlert, Play, RotateCw, ScrollText, Square, X } from 'lucide-react';
import { type Ask, AskPop, BusyIcon, hasSize, SizeObserver, useAsk } from 'pilot-ui';
import { WorkingCue } from '@/components/chat/working-cue';
import { EnvironmentChip } from '@/components/shared/environment-chip';
import { EtaBadge } from '@/components/shared/eta-badge';
import { LinkedText } from '@/components/shared/linked-text';
import { StepsButton } from '@/components/shared/steps-button';
import { Time } from '@/components/shared/time';
import { ItemHead } from '@/components/timeline/item-head';
import { useTabReplace } from '@/hooks/use-doc-tabs';
import { useNow } from '@/hooks/use-now';
import { isPhone } from '@/hooks/use-phone';
import type { ItemWrites } from '@/hooks/use-item-writes';
import { useShownProject } from '@/hooks/use-project-address';
import { titleOf, type TimelineItem } from '@/hooks/use-timeline';
import { offersRetry, offersStop, RESUMABLE, useAct, type Work } from '@/hooks/use-work-acts';
import { cn } from '@/lib/utils';
import { CLOSE_WORDS, LINE_CLOSE_WORDS, progressStepMark, RETRY_WORDS, stopActWords, workLine } from '@/lib/utils/status-labels';

/** How often the running time is counted again, in milliseconds. */
const TICK = 15_000;

type Actions = 'stop' | 'resume' | 'retry' | 'log';

/** The actions a session offers: a worker's Stop or Resume by its state, a job's Retry where it offers it, else its session log alone. */
function actionsOf(work: Work): Actions {
  if (work.pilots_own) return offersRetry(work) ? 'retry' : 'log';
  return offersStop(work) ? 'stop' : RESUMABLE.includes(work.state) ? 'resume' : 'log';
}

/** This browser's Retry or Close, told to the item, whose line takes the tile's place once it lands (item.tsx). */
export interface LineFocus {
  /** Retry or Close it is pressed, `from` its button. */
  start: (from: HTMLElement) => void;
  /** The act's answer: the item's session as it stands, or none where it was refused. */
  land: (work: Work | null) => void;
}

interface WorkItemProps {
  item: TimelineItem;
  writes: ItemWrites;
  lineFocus: LineFocus;
}

export function WorkItem({ item, writes, lineFocus }: WorkItemProps) {
  // The API gives every work item its session.
  const work = item.work!;
  const actions = actionsOf(work);
  const handoff = useHandoff(actions);
  return (
    <div className="item-body">
      <ItemHead
        item={item}
        onRetry={writes.retry}
        acts={
          <>
            <SessionLog item={item} />
            {actions === 'stop' && <Stop item={item} onStop={() => writes.stop(item.id)} handoff={handoff} />}
          </>
        }
      >
        {/* A job's environment is the store's once its start takes it. */}
        {!work.pilots_own && work.environment !== null && <EnvironmentChip name={work.environment.name} testId="timeline.work.environment" />}
        {underWay(work) && <Live since={work.state === 'running' ? work.started_at : null} scope="timeline.work" />}
        {work.estimate !== null && <Eta estimate={work.estimate} />}
      </ItemHead>
      <div className="item-title" title={titleOf(item)} data-testid="timeline.item.title">
        <LinkedText text={titleOf(item)} />
      </div>
      <Line work={work} />
      <Row item={item} writes={writes} actions={actions} handoff={handoff} lineFocus={lineFocus} steps={work.progress} />
    </div>
  );
}

interface Handoff {
  /** The ref of the actions' resting element: Stop's icon, or Resume's button. */
  button: (element: HTMLElement | null) => void;
  /** This browser's act starts from `from`, to swap the actions for the `to` ones. */
  start: (from: HTMLElement, to: Actions) => void;
  /** The act's answer: the item's session as it stands, or none where it was refused. */
  land: (work: Work | null) => void;
}

/**
 * The focus across a swap of the actions: onto the shown ones' resting element where this browser's
 * act made the swap, from the button that had the focus then, and nothing has the focus since. Every
 * swap ends the act's wait, as does an answer that leads to no swap.
 */
function useHandoff(shown: Actions): Handoff {
  const button = useRef<HTMLElement | null>(null);
  const awaited = useRef<Actions | null>(null);
  const setButton = useCallback((element: HTMLElement | null) => {
    button.current = element;
  }, []);
  useLayoutEffect(() => {
    const to = awaited.current;
    awaited.current = null;
    const focused = document.activeElement;
    if (to !== null && to === shown && (focused === null || focused === document.body)) button.current?.focus();
  }, [shown]);
  return {
    button: setButton,
    start: (from, to) => {
      awaited.current = document.activeElement === from ? to : null;
    },
    land: (work) => {
      if (work === null || actionsOf(work) !== awaited.current) awaited.current = null;
    },
  };
}

interface StopProps {
  item: TimelineItem;
  onStop: () => Promise<Work>;
  handoff: Handoff;
}

/**
 * Stop's icon in the head, its square red, and its question under it: its act Stop, in the
 * danger's colour, ends the session where it is, its words by the item's state its tooltip.
 */
function Stop({ item, onStop, handoff }: StopProps) {
  const ask = useAsk();
  const { anchor } = ask;
  const { button } = handoff;
  const { act, pending } = useAct(onStop);
  const ref = useCallback(
    (element: HTMLButtonElement | null) => {
      anchor(element);
      button(element);
    },
    [anchor, button],
  );
  return (
    <>
      <button
        ref={ref}
        type="button"
        className={cn('btn btn-ghost btn-sm btn-icon work-stop', ask.open && 'asking')}
        {...ask.trigger}
        title="Stop"
        aria-label="Stop"
        data-testid="timeline.work.stop"
      >
        <Square className="icon" aria-hidden="true" />
      </button>
      <AskPop
        ask={ask}
        label="Stop"
        icon={Square}
        tone="danger"
        title={stopActWords(item.work!)}
        pending={pending}
        onAct={(pressed) => {
          handoff.start(pressed, 'resume');
          void act(pressed).then(handoff.land);
        }}
        testId="timeline.work.stop-ask"
      />
    </>
  );
}

interface CloseProps {
  /** Writes the Close for good, and is refused where the record refuses it. */
  onClose: () => Promise<Work>;
  focus: LineFocus;
}

/**
 * The Close on the done line of a worker's run waiting on its documents, where the timeline offers
 * it (`waiting_on_documents`), among the line's actions: an icon, its name its tooltip, asking first
 * in words of its own (item.tsx).
 */
export function LineClose({ onClose, focus }: CloseProps) {
  const ask = useAsk();
  const { anchor } = ask;
  return (
    <>
      <button
        ref={anchor}
        type="button"
        className={cn('btn btn-ghost btn-sm btn-icon', ask.open && 'asking')}
        {...ask.trigger}
        title="Close"
        aria-label="Close"
        data-testid="timeline.line.close"
      >
        <X className="icon" aria-hidden="true" />
      </button>
      <CloseAsk ask={ask} onClose={onClose} focus={focus} words={LINE_CLOSE_WORDS} />
    </>
  );
}

/**
 * Close's question, under the Close beside Resume or a done line's: its act Close for good, in the
 * danger's colour, closes the item for good, `words` its tooltip. Once it lands the item's line
 * stands in its tile's place, or a done line is drawn anew, under the cancelled mark, and `focus`
 * has the focus onto its title (item.tsx).
 */
function CloseAsk({ ask, onClose, focus, words }: CloseProps & { ask: Ask<HTMLButtonElement>; words: string }) {
  const { act, pending } = useAct(onClose);
  return (
    <AskPop
      ask={ask}
      label="Close for good"
      icon={X}
      tone="danger"
      title={words}
      pending={pending}
      onAct={(pressed) => {
        focus.start(pressed);
        void act(pressed).then(focus.land);
      }}
      testId="timeline.work.close-ask"
    />
  );
}

interface RowProps {
  item: TimelineItem;
  writes: ItemWrites;
  actions: Actions;
  handoff: Handoff;
  lineFocus: LineFocus;
  steps: Work['progress'];
}

/** The row under the line, with the progress button, Resume and Close beside it, or a job's Retry; none where it has none of them. */
function Row({ item, writes, actions, handoff, lineFocus, steps }: RowProps) {
  if (steps.length === 0 && actions !== 'resume' && actions !== 'retry') return null;
  return (
    <div className="item-actions" data-testid="timeline.work.row">
      {steps.length > 0 && <Progress steps={steps} />}
      {actions === 'resume' && <Resume onResume={() => writes.resume(item.id)} handoff={handoff} />}
      {actions === 'resume' && <Close onClose={() => writes.close(item.id)} focus={lineFocus} />}
      {actions === 'retry' && <Retry onRetry={() => writes.retry(item.id)} focus={lineFocus} />}
    </div>
  );
}

/**
 * Close, beside Resume, asking first; disabled while the project is archived, which the API refuses
 * until Bring back.
 */
function Close({ onClose, focus }: CloseProps) {
  const { archived } = useShownProject();
  const ask = useAsk();
  const { anchor } = ask;
  return (
    <>
      <button
        ref={anchor}
        type="button"
        className={cn('btn btn-sm', ask.open && 'asking')}
        disabled={archived}
        {...ask.trigger}
        data-testid="timeline.work.close"
      >
        <X className="icon" aria-hidden="true" />
        Close
      </button>
      <CloseAsk ask={ask} onClose={onClose} focus={focus} words={CLOSE_WORDS} />
    </>
  );
}

/** The progress button: the steps the run published, behind the plan's donut and its popover, a step's why under its label there alone. */
function Progress({ steps }: { steps: Work['progress'] }) {
  return (
    <StepsButton
      steps={steps.map((step) => ({ id: step.code, title: step.label, why: step.why, mark: progressStepMark(step.state) }))}
      name="Progress"
      anchorClassName="progress-anchor"
      testId="timeline.work.progress"
      popoverTestId="timeline.work.steps"
    />
  );
}

/** Resume, disabled while the project is archived, which the API refuses until Bring back; it starts Pilot's work (F59.3). */
function Resume({ onResume, handoff }: { onResume: () => Promise<Work>; handoff: Handoff }) {
  const { archived } = useShownProject();
  const { act, pending } = useAct(onResume);
  return (
    <button
      ref={(element) => handoff.button(element)}
      type="button"
      className="btn btn-sm btn-primary"
      disabled={pending || archived}
      onClick={(event) => {
        handoff.start(event.currentTarget, 'stop');
        void act(event.currentTarget).then(handoff.land);
      }}
      data-testid="timeline.work.resume"
    >
      <BusyIcon busy={pending} starts>
        <Play className="icon" aria-hidden="true" />
      </BusyIcon>
      Resume
    </button>
  );
}

/**
 * A job's Retry, where a worker's Resume is, asking first in the one question under it, its act
 * Retry in the primary; disabled while the project is archived, which the API refuses until Bring
 * back. The act starts Pilot's work, so it carries the job's mark, Retry, which only asks, keeping
 * its own (F59.3).
 */
function Retry({ onRetry, focus }: { onRetry: () => Promise<Work>; focus: LineFocus }) {
  const { archived } = useShownProject();
  const { act, pending } = useAct(onRetry);
  const ask = useAsk();
  const { anchor } = ask;
  return (
    <>
      <button
        ref={anchor}
        type="button"
        className={cn('btn btn-sm btn-primary', ask.open && 'asking')}
        disabled={archived}
        {...ask.trigger}
        data-testid="timeline.work.retry"
      >
        <RotateCw className="icon" aria-hidden="true" />
        Retry
      </button>
      <AskPop
        ask={ask}
        label="Retry"
        icon={RotateCw}
        tone="primary"
        title={RETRY_WORDS}
        starts
        pending={pending}
        onAct={(pressed) => {
          focus.start(pressed);
          void act(pressed).then(focus.land);
        }}
        testId="timeline.work.retry-ask"
      />
    </>
  );
}

/** Its run is under way: it comes up, or runs; held, once nothing holds it. */
const underWay = (work: Work) =>
  work.state === 'starting' || work.state === 'running' || (work.state === 'held' && work.held_reason === null);

/**
 * A run under way, a work item's or Pilot's answer in a conversation (conversation.tsx): a pulse,
 * and beside it the running time once `since`, when its run began; its test ids `<scope>.live` and
 * `<scope>.running`.
 */
export function Live({ since, scope }: { since: string | null; scope: string }) {
  return (
    <span className="work-live" data-testid={`${scope}.live`}>
      <span className="pulse" aria-hidden="true" />
      {since !== null && <Running since={since} testId={`${scope}.running`} />}
    </span>
  );
}

/** The running time from when its run began, the figure alone, "17m"; "Running for 17m" its tooltip and its accessible name. */
function Running({ since, testId }: { since: string; testId: string }) {
  const figure = span(useNow(TICK) - Date.parse(since));
  return (
    <span role="timer" title={`Running for ${figure}`} aria-label={`Running for ${figure}`} data-testid={testId}>
      {figure}
    </span>
  );
}

/**
 * The badge of the time the work item still takes, alone. In the head's row it stands after the
 * running time, 4 px past the head's gap; where that row wraps with it in it, it takes a line of its own under
 * it (`eta-below`, timeline.css), the row as it was. On a phone the kind's word gives way first
 * (`kind-tight`), where that alone keeps the badge in the row, and stays where it does not, unless
 * the row's buttons wrap even with the badge under it. The row is measured with the link icon and
 * Discuss shown (`eta-fit`), so that the mouse showing them moves nothing. In a page that is hidden it
 * stands as it was, and what changed meanwhile is measured as the page is shown.
 */
function Eta({ estimate }: { estimate: NonNullable<Work['estimate']> }) {
  const [box, setBox] = useState<HTMLDivElement | null>(null);
  useLayoutEffect(() => {
    if (box === null) return undefined;
    const head = box.closest<HTMLElement>('.item-head')!;
    // The width the row was measured at last, 0 while what changed has not been measured.
    let width = 0;
    // React writes `className` only when it changes, so the classes set here stay.
    const fit = () => {
      width = head.clientWidth;
      if (!hasSize(head)) return;
      head.classList.remove('eta-below', 'kind-tight');
      head.classList.add('eta-fit');
      settle(head, box, isPhone());
      head.classList.remove('eta-fit');
    };
    fit();
    // The line it takes changes the head's height, never its width.
    const resized = new SizeObserver(() => {
      if (head.clientWidth !== width) fit();
    });
    resized.observe(head);
    const changed = new MutationObserver(fit);
    changed.observe(head, { childList: true, subtree: true, characterData: true });
    return () => {
      resized.disconnect();
      changed.disconnect();
      head.classList.remove('eta-below', 'kind-tight');
    };
  }, [box]);
  return (
    <div ref={setBox} className="work-eta">
      <EtaBadge estimate={estimate} testId="timeline.work.eta" />
    </div>
  );
}

/** Places the badge `box` in the `head`'s row or under it, on a `phone` the kind's word giving way where that keeps it in the row. */
function settle(head: HTMLElement, box: HTMLElement, phone: boolean): void {
  const last = head.lastElementChild!;
  // Cut where the badge or the head's last part wraps under the row.
  const cut = (parts: Element[]) => {
    const row = head.firstElementChild!.getBoundingClientRect().bottom;
    return parts.some((part) => part.getBoundingClientRect().top >= row - 1);
  };
  if (!cut([box, last])) return;
  if (phone) {
    head.classList.add('kind-tight');
    if (!cut([box, last])) return;
    head.classList.remove('kind-tight');
  }
  head.classList.add('eta-below');
  if (phone && cut([last])) head.classList.add('kind-tight');
}

/** A run's length as the head counts it: "0m", "12m", "1h 5m", past six hours "7h", past two days "2d". */
function span(ms: number): string {
  const minutes = Math.round(Math.max(ms, 0) / 60_000);
  if (minutes < 60) return `${minutes}m`;
  const hours = Math.floor(minutes / 60);
  if (hours < 48) return minutes % 60 && hours < 6 ? `${hours}h ${minutes % 60}m` : `${hours}h`;
  return `${Math.round(hours / 24)}d`;
}

/** The item's one line (`workLine`). */
export function Line({ work }: { work: Work }) {
  const line = workLine(work);
  if (line === null) return null;
  const shared = { 'data-testid': 'timeline.work.line', 'data-state': work.state };
  switch (line.kind) {
    case 'cue':
      return (
        <div className="work-line" {...shared}>
          <WorkingCue activity={line.activity} words={line.step} animate={false} />
          {line.detail !== null && (
            <>
              <span className="sep" aria-hidden="true">
                ·
              </span>
              <span className="detail" title={line.detail} data-testid="timeline.work.detail">
                {line.detail}
              </span>
            </>
          )}
        </div>
      );
    case 'stopped':
      return (
        <div className="work-line ended" {...shared}>
          <Square className="icon" aria-hidden="true" />
          <span>
            {line.text}
            {line.at !== null && (
              <>
                {' · '}
                <Time at={line.at} format="clock" />
              </>
            )}
            {line.cause !== null && ` · ${line.cause}`}
          </span>
        </div>
      );
    case 'failed':
      return (
        <div className="work-line ended" {...shared}>
          <CircleAlert className="icon" aria-hidden="true" />
          <span>
            Failed
            {line.error !== null && ` · ${line.error}`}
          </span>
        </div>
      );
    default: {
      const unknown: never = line;
      return unknown;
    }
  }
}

/** Session log's icon: the session log in the overlay, at its address under the project's, by the item's id, its session's. */
function SessionLog({ item }: { item: TimelineItem }) {
  const { address } = useShownProject();
  const replace = useTabReplace();
  return (
    <Link
      to="/projects/$address/sessions/$sessionId"
      params={{ address, sessionId: item.id }}
      replace={replace}
      className="btn btn-ghost btn-sm btn-icon work-log"
      title="Session log"
      aria-label="Session log"
      data-testid="timeline.work.session-log"
    >
      <ScrollText className="icon" aria-hidden="true" />
    </Link>
  );
}
