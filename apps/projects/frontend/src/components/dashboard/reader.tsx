/**
 * The reader (F165.2 to F165.4; the mockup's `reader.js`): the conversation the drawer reads, in place of
 * its list, whole, every call over all time with no chips. Its head has the way back to the list, the
 * conversation's name and the drawer's cross; under it its facts, and on a sub-agent's the conversation
 * that started it, a press on which reads that one at the call that did; then a line where the reader stops
 * short of its end, and one where its long blocks come as they open (F165.7). Below stand the rail of its calls at the left, which gives way to the conversation in a
 * narrow drawer, and the conversation (`reader-calls.tsx`), each scrolling by itself
 * (`use-reader-scroll.ts`).
 *
 * The calls and their figures are the record's (`callsQuery`), the name, what started it and the texts the
 * reading's (`use-reader-texts.ts`), which the collector serves: a conversation whose transcript it refuses
 * or holds no more says so over the calls, which stand. Both are kept current as a figure is (F160.6), the
 * place read standing meanwhile; one that fails stands in the banner with its Retry (F160.8). `Reader`
 * reads them; what stands is `ReaderBody`'s.
 */

import { useCallback, useLayoutEffect, useMemo, useRef, useState, type RefCallback } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ArrowLeft, X } from 'lucide-react';
import { useFailureShown } from '@/hooks/use-dashboard-view';
import type { CallSelection } from '@/hooks/use-call-selection';
import type { DrawerMoves } from '@/hooks/use-drawer';
import type { KeptBox } from '@/hooks/use-kept-scroll';
import { callAtTop, useReaderScroll } from '@/hooks/use-reader-scroll';
import { openedIn, ReaderOpenedContext } from '@/hooks/use-reader-folds';
import { useReaderTexts } from '@/hooks/use-reader-texts';
import { callsQuery, labelQuery } from '@/lib/dashboard/queries';
import { afterWords, cutWords, factsOf, placed, stopWords, unreadWords, type CallColumns, type Calls, type Reading } from '@/lib/dashboard/reader';
import type { CallTexts, Place } from '@/lib/dashboard/reader-texts';
import { useUiStateInstrumentation } from '@/lib/test/ui-state';
import { ConversationCalls, Rail } from './reader-calls';
import './reader.css';

const NO_CALLS: CallColumns = { figures: [], shows: [], zone: '' };

interface ReaderProps {
  /** The tab that reads it, by its id. */
  tab: string;
  conversation: string;
  /** The call selected in it; none where none is. */
  selection: CallSelection | null;
  moves: DrawerMoves;
  /** The box the conversation scrolls in, whose scroll the tab keeps. */
  kept: KeptBox;
}

export function Reader({ tab, conversation, selection, moves, kept }: ReaderProps) {
  const callsRead = useQuery(callsQuery(conversation));
  const { read, texts, drawn, ask, fetching, error } = useReaderTexts(conversation, selection?.call ?? null);
  useFailureShown(callsRead);
  useUiStateInstrumentation('dashboard.reader', { isLoading: callsRead.isFetching || fetching || !(drawn || error !== null), error: callsRead.error ?? error, getReadyMetadata: () => ({ conversation }) });
  // The name the page was told as the conversation was opened, until its reading names it.
  const told = useQuery({ ...labelQuery('conversation', conversation, ''), enabled: false }).data;
  return (
    <ReaderBody
      tab={tab}
      conversation={conversation}
      name={read.data?.label ?? told ?? 'Conversation'}
      calls={callsRead.data}
      callsFailed={callsRead.isError}
      reading={read.data}
      texts={texts}
      busy={callsRead.isFetching || !drawn}
      failed={error !== null}
      ask={ask}
      selection={selection}
      moves={moves}
      kept={kept}
    />
  );
}

interface ReaderBodyProps extends ReaderProps {
  name: string;
  /** Its calls and their figures; none until they have come. */
  calls: Calls | undefined;
  callsFailed: boolean;
  /** What started it, whether its texts are served and how they come; none until it has come. */
  reading: Reading | undefined;
  /** The texts that have come, by call: a new map as more do, each call's the same object for as long as it says the same. */
  texts: ReadonlyMap<number, CallTexts>;
  /** More of it is on its way, or it is read again. */
  busy: boolean;
  /** A read of its texts failed. */
  failed: boolean;
  /** Asks the block at a place whole; the same function always. */
  ask: (place: Place) => void;
}

/** The conversation as it stands, in place of the drawer's list. */
export function ReaderBody({ tab, conversation, name, calls, callsFailed, reading, texts, busy, failed, ask, selection, moves, kept }: ReaderBodyProps) {
  const call = selection?.call ?? null;
  const all = useMemo(() => (calls === undefined ? [] : placed(calls)), [calls]);
  // The same objects for as long as they say the same, so that a read again draws the calls that changed alone.
  const { figures, shows, zone } = calls ?? NO_CALLS;
  const columns = useMemo(() => ({ figures, shows, zone }), [figures, shows, zone]);
  const stopped = calls === undefined ? null : stopWords(calls);
  const unread = reading === undefined ? null : unreadWords(reading);
  const cut = reading === undefined ? null : cutWords(reading);
  const follow = reading?.whole !== false;
  const waits = failed ? 'The rest did not load' : 'Loading the rest…';
  const [held] = useState(() => openedIn(tab, conversation));
  const opened = useMemo(() => ({ opened: held, ask, follow, waits }), [held, ask, follow, waits]);
  const startedBy = reading?.started_by ?? null;

  const box = useRef<HTMLElement | null>(null);
  const rail = useRef<HTMLElement>(null);
  const { scrollRef } = kept;
  const boxRef = useCallback<RefCallback<HTMLElement>>(
    (element) => {
      box.current = element;
      const leave = scrollRef(element);
      return () => {
        box.current = null;
        if (typeof leave === 'function') leave();
      };
    },
    [scrollRef],
  );
  useReaderScroll({ conversation: box, rail }, selection, calls !== undefined, kept);

  const latest = useRef(moves);
  useLayoutEffect(() => {
    latest.current = moves;
  });
  const [select] = useState((): DrawerMoves['select'] => (to, from) => latest.current.select(to, from));
  const [readStarted] = useState(() => (started: string) => latest.current.read(started, null, null));
  return (
    <>
      <div className="dash-drawer-head">
        <button type="button" className="btn btn-ghost btn-sm btn-icon" title="Back to the list" aria-label="Back to the list" onClick={moves.back} data-testid="dashboard.reader.back">
          <ArrowLeft className="icon" aria-hidden="true" />
        </button>
        <div className="title" title={name} data-testid="dashboard.reader.title">
          <b>{name}</b>
        </div>
        <button type="button" className="btn btn-ghost btn-sm btn-icon" title="Close" aria-label="Close" onClick={moves.close} data-testid="dashboard.drawer.close">
          <X className="icon" aria-hidden="true" />
        </button>
      </div>
      <div className="rd" data-testid="dashboard.reader">
        <div className="rd-facts">
          <div className="fact" data-testid="dashboard.reader.facts">
            {calls === undefined ? (callsFailed ? 'The calls did not load' : 'Loading the calls…') : factsOf(calls).join(' · ')}
          </div>
          {startedBy !== null && (
            <div className="fact" data-testid="dashboard.reader.started-by">
              Started by{' '}
              <button type="button" className="rd-link" title={`${startedBy.label}: read it at the call that started this one`} onClick={() => moves.read(startedBy.conversation, startedBy.call, startedBy.label)}>
                {startedBy.label}
              </button>
            </div>
          )}
        </div>
        {stopped !== null && (
          <p className="rd-note" data-testid="dashboard.reader.stopped">
            {stopped}
          </p>
        )}
        {cut !== null && (
          <p className="rd-note" data-testid="dashboard.reader.cut">
            {cut}
          </p>
        )}
        <div className="rd-columns">
          {calls !== undefined && <Rail columns={columns} placed={all} texts={texts} selected={call} onSelect={select} readNow={() => (box.current === null ? null : callAtTop(box.current))} boxRef={rail} />}
          <div className="rd-texts">
            {unread !== null && (
              <p className="rd-note" data-testid="dashboard.reader.unread">
                {unread}
              </p>
            )}
            <div ref={boxRef} className="rd-conversation" role="region" tabIndex={0} aria-label="The conversation" aria-busy={busy} data-testid="dashboard.reader.conversation">
              <div className="rd-column">
                {calls !== undefined && (
                  <ReaderOpenedContext value={opened}>
                    <ConversationCalls columns={columns} placed={all} texts={texts} selected={call} onSelect={select} absent={unread !== null ? null : failed ? 'The texts did not load' : '…'} after={afterWords(calls)} onRead={readStarted} />
                  </ReaderOpenedContext>
                )}
              </div>
            </div>
          </div>
        </div>
      </div>
    </>
  );
}
