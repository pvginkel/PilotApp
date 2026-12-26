/**
 * The calls of the conversation the reader shows (F165.3, F165.4; the mockup's `reader.js`, `drawCalls`
 * and `bar`), twice, from what `lib/dashboard/reader.ts` says of each: the rail's lines, each the call's
 * time, dimmed where it is that of the line before, what it did, its events' signs and its cost, the days
 * heads that stay in sight while their calls scroll, a long wait a line of its own; and the conversation,
 * a section a call under its bar, which stays in sight while the call is read, its texts under the bar
 * (`reader-texts.tsx`). The day and a long wait stand before their call in both, one past the cache's
 * lifetime with its sign.
 *
 * What a call did is the labeller's class of it until its texts have come, which say it, and which of its
 * tools failed, for the line's signs and the bar.
 *
 * The up and down keys on the rail select the call before and after, Home and End the first and the last;
 * with none selected an arrow starts at the one read. A line and a section are drawn anew by their own call,
 * its texts and by being selected alone.
 *
 * A press on a line and one on a bar each select the call, which is marked on both (F165.6).
 */

import { memo, type KeyboardEvent, type Ref } from 'react';
import { TriangleAlert } from 'lucide-react';
import type { DrawerMoves } from '@/hooks/use-drawer';
import { toneOf } from '@/lib/dashboard/events';
import { barOf, classOf, costOf, signsOf, TOOL_ERROR, wrongsOf, type Call, type CallColumns, type PlacedCall } from '@/lib/dashboard/reader';
import { didWords, failedTools, type CallTexts } from '@/lib/dashboard/reader-texts';
import { cn } from '@/lib/utils';
import { EventSign, SIGN_SMALL } from './event-sign';
import { CallBody } from './reader-texts';

interface CallProps {
  columns: CallColumns;
  call: Call;
  /** Its texts; none where they have not come. */
  texts: CallTexts | undefined;
  selected: boolean;
}

interface CallsProps {
  columns: CallColumns;
  placed: readonly PlacedCall[];
  /** The texts that have come, by call. */
  texts: ReadonlyMap<number, CallTexts>;
  selected: number | null;
  /** Selects a call, from the rail or from its bar; the same function for as long as the reader is open. */
  onSelect: DrawerMoves['select'];
}

interface RailProps extends CallsProps {
  /** The call read now, where none is selected. */
  readNow: () => number | null;
  boxRef: Ref<HTMLElement>;
}

/** Where a key goes among `count` calls from the one at `at`; none for any other key. */
function keyedTo(key: string, at: number, count: number): number | null {
  switch (key) {
    case 'ArrowUp':
      return Math.max(at - 1, 0);
    case 'ArrowDown':
      return Math.min(at + 1, count - 1);
    case 'Home':
      return 0;
    case 'End':
      return count - 1;
    default:
      return null;
  }
}

export function Rail({ columns, placed, texts, selected, onSelect, readNow, boxRef }: RailProps) {
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey || placed.length === 0) return;
    const at = placed.findIndex(({ call }) => call.call === selected);
    const to = keyedTo(event.key, at, placed.length);
    if (to === null) return;
    event.preventDefault();
    const next = at < 0 && event.key.startsWith('Arrow') ? readNow() : placed[to].call.call;
    if (next !== null && next !== selected) onSelect(next, 'rail');
  };
  return (
    <nav ref={boxRef} className="rd-rail" aria-label="The calls" tabIndex={0} onKeyDown={onKeyDown} data-testid="dashboard.reader.rail">
      {placed.map(({ call, day, wait, time, same }) => (
        <RailCall key={call.call} columns={columns} call={call} texts={texts.get(call.call!)} day={day} wait={wait} time={time} same={same} selected={call.call === selected} onSelect={onSelect} />
      ))}
    </nav>
  );
}

/** The sign of what went wrong in a call: an event's kind's, or, for a tool's error, which is no event, the alert's. */
function WrongSign({ kind, isError }: { kind: string; isError: boolean }) {
  if (kind === TOOL_ERROR) return <TriangleAlert className="evicon tool" size={SIGN_SMALL} aria-hidden="true" data-testid="dashboard.reader.tool-error" />;
  return <EventSign kind={kind} isError={isError} size={SIGN_SMALL} />;
}

const RailCall = memo(function RailCall({ columns, call, texts, day, wait, time, same, selected, onSelect }: CallProps & Omit<PlacedCall, 'past'> & Pick<RailProps, 'onSelect'>) {
  const did = didWords(texts);
  const signs = signsOf(call, failedTools(texts, call));
  return (
    <>
      {wait !== null && (
        <div className="rd-railwait" title="The wait between two calls" data-testid="dashboard.reader.rail.wait">
          {wait}
        </div>
      )}
      {day !== null && (
        <div className="rd-railday" data-testid="dashboard.reader.rail.day">
          {day}
        </div>
      )}
      <button
        type="button"
        tabIndex={-1}
        className={cn('rd-line', selected && 'sel')}
        aria-current={selected || undefined}
        title={call.label ?? undefined}
        onClick={() => onSelect(call.call!, 'rail')}
        data-call={call.call}
        data-testid="dashboard.reader.rail.call"
      >
        <span className={cn('time', same && 'same')}>{time}</span>
        <span className={cn('did', did === null && 'class')} title={did?.title}>
          {did?.line ?? classOf(columns, call)}
        </span>
        {signs.length > 0 && (
          <span className="signs">
            {signs.map(({ kind, isError, words }) => (
              <span key={kind} className="sign" title={words} data-testid="dashboard.reader.rail.sign">
                <WrongSign kind={kind} isError={isError} />
              </span>
            ))}
          </span>
        )}
        <span className="cost">{costOf(columns, call)}</span>
      </button>
    </>
  );
});

interface ConversationCallsProps extends CallsProps {
  /** What stands for a call's texts that have not come; none where there are none to read, and a call is its bar alone. */
  absent: string | null;
  /** What stands over what followed the last call. */
  after: string;
  /** Reads the conversation of a sub-agent a call started; the same function for as long as the reader is open. */
  onRead: (conversation: string) => void;
}

/** The conversation's calls, one under another. */
export function ConversationCalls({ columns, placed, texts, selected, onSelect, absent, after, onRead }: ConversationCallsProps) {
  return placed.map(({ call, day, wait, past }, index) => (
    <ConversationCall
      key={call.call}
      columns={columns}
      call={call}
      before={index === 0 ? undefined : texts.get(placed[index - 1].call.call!)}
      texts={texts.get(call.call!)}
      day={day}
      wait={wait}
      past={past}
      selected={call.call === selected}
      onSelect={onSelect}
      absent={absent}
      after={index === placed.length - 1 ? after : null}
      onRead={onRead}
    />
  ));
}

interface ConversationCallProps extends CallProps, Pick<PlacedCall, 'day' | 'wait' | 'past'>, Pick<ConversationCallsProps, 'onSelect' | 'absent' | 'onRead'> {
  before: CallTexts | undefined;
  after: string | null;
}

const ConversationCall = memo(function ConversationCall({ columns, call, before, texts, day, wait, past, selected, onSelect, absent, after, onRead }: ConversationCallProps) {
  return (
    <>
      {(day !== null || wait !== null) && (
        <div className={cn('rd-gap', day !== null && 'day', past && 'past')} data-testid="dashboard.reader.gap">
          <span className="words">
            {past && <EventSign kind="past_ttl" isError={false} size={SIGN_SMALL} />}
            {gapWords(day, wait, past)}
          </span>
        </div>
      )}
      <section className="rd-call" aria-label={call.label ?? undefined} data-call={call.call} data-testid="dashboard.reader.call">
        <CallBar columns={columns} call={call} texts={texts} past={past} selected={selected} onSelect={onSelect} />
        {absent !== null && <CallBody before={before} own={texts} absent={absent} after={after} zone={columns.zone} onRead={onRead} />}
      </section>
    </>
  );
});

/** What stands before a call: its day, the wait it ended, or both. */
function gapWords(day: string | null, wait: string | null, past: boolean): string | null {
  if (wait === null) return day;
  const waited = `${wait} wait${past ? ', past the cache’s lifetime' : ''}`;
  return day === null ? waited : `${day} · after a ${waited}`;
}

/** A call's bar: its time and its model, its figures, each with what it is, and under them what went wrong; a press on it selects the call. */
function CallBar({ columns, call, texts, past, selected, onSelect }: CallProps & Pick<PlacedCall, 'past'> & Pick<CallsProps, 'onSelect'>) {
  const { time, exact, model, figures } = barOf(columns, call);
  const wrongs = wrongsOf(columns, call, past, failedTools(texts, call));
  return (
    <div
      role="button"
      tabIndex={-1}
      className={cn('rd-bar', selected && 'sel')}
      aria-current={selected || undefined}
      title="A click selects this call"
      onClick={() => onSelect(call.call!, 'bar')}
      data-testid="dashboard.reader.bar"
    >
      <span className="when" title={exact}>
        {time}
      </span>
      <span>{model}</span>
      <span className="figures">
        {figures.map(({ name, words, title }) => (
          <span key={name} className="figure" title={title} data-testid="dashboard.reader.bar.figure">
            {name} <span className="v">{words}</span>
          </span>
        ))}
      </span>
      {wrongs.length > 0 && (
        <span className="wrongs">
          {wrongs.map(({ kind, isError, words }) => (
            <span key={`${kind} ${words}`} className={cn('wrong', toneOf(kind, isError))} data-testid="dashboard.reader.bar.wrong">
              <WrongSign kind={kind} isError={isError} />
              {words}
            </span>
          ))}
        </span>
      )}
    </div>
  );
}
