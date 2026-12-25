/**
 * The calls of the conversation the reader shows (F165.3, F165.4; the mockup's `reader.js`, `drawCalls`
 * and `bar`), twice, from what `lib/dashboard/reader.ts` says of each: the rail's lines, each the call's
 * time, dimmed where it is that of the line before, what it did, its events' signs and its cost, the days
 * heads that stay in sight while their calls scroll, a long wait a line of its own; and the conversation,
 * a section a call under its bar, which stays in sight while the call is read. The day and a long wait
 * stand before their call in both, one past the cache's lifetime with its sign.
 *
 * The up and down keys on the rail select the call before and after, Home and End the first and the last;
 * with none selected an arrow starts at the one read. A line and a bar are drawn anew by their own call and by
 * being selected alone.
 */

import { memo, type KeyboardEvent, type Ref } from 'react';
import { toneOf } from '@/lib/dashboard/events';
import { barOf, classOf, costOf, signsOf, wrongsOf, type Call, type CallColumns, type PlacedCall } from '@/lib/dashboard/reader';
import { cn } from '@/lib/utils';
import { EventSign, SIGN_SMALL } from './event-sign';

interface CallProps {
  columns: CallColumns;
  call: Call;
  selected: boolean;
}

interface RailProps {
  columns: CallColumns;
  placed: readonly PlacedCall[];
  selected: number | null;
  /** Selects a call; the same function for as long as the reader is open. */
  onSelect: (call: number) => void;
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

export function Rail({ columns, placed, selected, onSelect, readNow, boxRef }: RailProps) {
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey || placed.length === 0) return;
    const at = placed.findIndex(({ call }) => call.call === selected);
    const to = keyedTo(event.key, at, placed.length);
    if (to === null) return;
    event.preventDefault();
    const next = at < 0 && event.key.startsWith('Arrow') ? readNow() : placed[to].call.call;
    if (next !== null && next !== selected) onSelect(next);
  };
  return (
    <nav ref={boxRef} className="rd-rail" aria-label="The calls" tabIndex={0} onKeyDown={onKeyDown} data-testid="dashboard.reader.rail">
      {placed.map(({ call, day, wait, time, same }) => (
        <RailCall key={call.call} columns={columns} call={call} day={day} wait={wait} time={time} same={same} selected={call.call === selected} onSelect={onSelect} />
      ))}
    </nav>
  );
}

const RailCall = memo(function RailCall({ columns, call, day, wait, time, same, selected, onSelect }: CallProps & Omit<PlacedCall, 'past'> & Pick<RailProps, 'onSelect'>) {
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
        onClick={() => onSelect(call.call!)}
        data-call={call.call}
        data-testid="dashboard.reader.rail.call"
      >
        <span className={cn('time', same && 'same')}>{time}</span>
        <span className="did">{classOf(columns, call)}</span>
        {call.events.length > 0 && (
          <span className="signs">
            {signsOf(call).map(({ kind, isError, words }) => (
              <span key={kind} className="sign" title={words} data-testid="dashboard.reader.rail.sign">
                <EventSign kind={kind} isError={isError} size={SIGN_SMALL} />
              </span>
            ))}
          </span>
        )}
        <span className="cost">{costOf(columns, call)}</span>
      </button>
    </>
  );
});

/** The conversation's calls, one under another. */
export function ConversationCalls({ columns, placed, selected }: Pick<RailProps, 'columns' | 'placed' | 'selected'>) {
  return placed.map(({ call, day, wait, past }) => <ConversationCall key={call.call} columns={columns} call={call} day={day} wait={wait} past={past} selected={call.call === selected} />);
}

const ConversationCall = memo(function ConversationCall({ columns, call, day, wait, past, selected }: CallProps & Pick<PlacedCall, 'day' | 'wait' | 'past'>) {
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
        <CallBar columns={columns} call={call} past={past} selected={selected} />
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

/** A call's bar: its time and its model, its figures, each with what it is, and under them what went wrong. */
function CallBar({ columns, call, past, selected }: CallProps & { past: boolean }) {
  const { time, exact, model, figures } = barOf(columns, call);
  const wrongs = wrongsOf(columns, call, past);
  return (
    <div className={cn('rd-bar', selected && 'sel')} data-testid="dashboard.reader.bar">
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
              <EventSign kind={kind} isError={isError} size={SIGN_SMALL} />
              {words}
            </span>
          ))}
        </span>
      )}
    </div>
  );
}
