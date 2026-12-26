/**
 * An item on the timeline. A prose item open is its head (F12), its title and its text, the prose
 * drawn as GFM (F29.1) and whole, a one-ask item's block answered in its place (F19.1, F20, F21),
 * Pilot's alert and its note on the item at the top of its panel, over Pilot's note on its block
 * (F168.6, F168.5), and a notice's Read alone under its text (F23),
 * and Pilot's dots at its end while Pilot writes it (F35); a confirmation is a card of its own
 * (F22), a short document stands inline (F24.1), and a larger one and a review leave a card
 * (F24.2, F25.1); the archive question is its two buttons (F5.6); a debrief's notice is its box, its
 * stages' times, Pilot's lines, the debriefs it carries under Details and its Read
 * (debrief-notice.tsx, F26.13). A one-ask item whose writer Pilot
 * asked about its block carries the block's mark in its head (F52.2; writer-asked.tsx).
 * Its attachments follow its text (F17.5). An urgent one is tinted (F10.1), and one
 * whose latest save is held shows its last published text with a dashed border, a concept (F78). A
 * work item open is its session's (work.tsx, F26); a job retried, the setup's, done at its retry
 * (F26.16), reads as its retry's line, quiet as a done work item's, an orange triangle its icon,
 * when it was retried its time (F26.4). An item Pilot is working on is one line in its
 * place, its kind's icon a dashed circle, what Pilot does on it its button, its actions as a done
 * line's (F13.7, F12.1, F24.1). Done, an item is its line (F13.1, F13.2), its
 * title opening what is behind it, with its attachments' indicator (F13.6) and *In the chat* after a
 * one-ask item's answer given in the chat (F42.3), and its actions under the mouse (F13.8): Open
 * (F13.3), Undo while the record offers it (F14.1), the link icon and Discuss (F187.1, F13.4); a work item's is quieter,
 * its Open the session log (F13.5, F26.6), and where its stage session gave a debrief it carries
 * the Debrief, shown always, on a phone too, right of the actions under the mouse (F26.6, D158). Pilot's job on an item shows on it, its line's or its
 * head's (job.tsx, F59.1). A wait open is its own (wait.tsx, F27); done, its line has nothing behind
 * it, no Open and no Undo, and the note Pilot closed it with under its title (F27.4); a debrief's
 * notice's line has nothing behind it either, its Undo kept (F26.13). On a phone the line has Undo alone among its actions,
 * and a tap on it opens what its title opens, as a view whose head carries the link icon and Discuss, or, on a line
 * with nothing behind it, a menu of its actions under it, its job, *Copy link* and Discuss (F13.9, F187.2).
 * On the timeline an open item folds by the kind in its head (fold.ts, F12.3): folded, it is its
 * head and about three lines, the last fading out, everything in it drawn and taking nothing, and
 * the box its own one control, a press or Enter anywhere on it unfolding it. A done line and the
 * line of an item Pilot is working on never fold: the fold shows again once the item is the
 * person's. The focus follows this browser's own press: onto the box it folded, and back onto the
 * kind of the box it unfolded.
 */

import { useCallback, useLayoutEffect, useRef, useState, type AnimationEvent, type KeyboardEvent, type MouseEvent, type ReactNode, type RefObject } from 'react';
import { Link, useNavigate } from '@tanstack/react-router';
import { Check, CircleDashed, FileText, MessagesSquare, ScrollText, StickyNote, TriangleAlert, Undo2, X } from 'lucide-react';
import { DiscussPair } from '@/components/chat/discuss-button';
import { InChatButton } from '@/components/chat/in-chat-button';
import { BusyIcon } from '@/components/shared/busy-icon';
import { LinkButton } from '@/components/shared/link-button';
import { LinkedText } from '@/components/shared/linked-text';
import { Markdown } from '@/components/shared/markdown';
import { ProseOfContext } from '@/components/shared/prose-of';
import { Time } from '@/components/shared/time';
import { ArchiveQuestion } from '@/components/timeline/archive-question';
import { Attachments, LineAttachments } from '@/components/timeline/attachments';
import { Block } from '@/components/timeline/block';
import { CancelledMark } from '@/components/timeline/cancelled-mark';
import { DebriefButton } from '@/components/timeline/debrief-button';
import { DebriefNotice } from '@/components/timeline/debrief-notice';
import { Confirmation } from '@/components/timeline/confirmation';
import { DocumentCard, InlineDocument } from '@/components/timeline/document';
import { isCard } from '@/components/timeline/document-state';
import { blockKey } from '@/components/timeline/flash';
import { useFolds } from '@/components/timeline/fold';
import { ItemHead } from '@/components/timeline/item-head';
import { JobButton, JobMark, JobMenuRow } from '@/components/timeline/job';
import { isOneAsk, kindOf } from '@/components/timeline/kinds';
import { onControl } from '@/components/timeline/line-tap';
import { PilotsButton } from '@/components/timeline/pilots';
import { DocumentNote } from '@/components/timeline/pilots-note';
import { sectionOpenings } from '@/components/timeline/sections';
import { SendAlert } from '@/components/timeline/send-alert';
import { UserAvatar } from '@/components/timeline/user-avatar';
import { WaitItem } from '@/components/timeline/wait';
import { LineClose, WorkItem, type LineFocus } from '@/components/timeline/work';
import { PilotWriting } from '@/components/timeline/writing';
import { useNoChoice } from '@/hooks/use-choice';
import { useDiscuss } from '@/hooks/use-discuss';
import { useDismiss } from '@/hooks/use-dismiss';
import { useTabReplace } from '@/hooks/use-doc-tabs';
import type { ItemWrites } from '@/hooks/use-item-writes';
import { useMarkPress } from '@/hooks/use-marks';
import { usePhone } from '@/hooks/use-phone';
import { useShownProject } from '@/hooks/use-project-address';
import {
  blocksOf,
  isActionable,
  isProse,
  retriedOf,
  titleOf,
  type BodyPart,
  type PilotsWork,
  type TimelineItem,
  type TimelineUser,
} from '@/hooks/use-timeline';
import { usePerson } from '@/hooks/use-self';
import { cn } from '@/lib/utils';
import { jobForm } from '@/lib/utils/status-labels';

interface ItemProps {
  item: TimelineItem;
  /** Newly arrived: it flashes once. */
  fresh: boolean;
  /** Gone to: it flashes once, a jump's flash (F185.7). */
  flash: boolean;
  onFlashed: () => void;
  /** What a press on it writes. */
  writes: ItemWrites;
}

export function Item({ item, fresh, flash, onFlashed, writes }: ItemProps) {
  const done = item.done !== null;
  const [asked] = blocksOf(item);
  useNoChoice(done && isOneAsk(item) && asked !== undefined ? blockKey(item.id, asked.id) : null);
  // The API gives what Pilot does only on an open item.
  const pilots = item.pilots_work;
  const retried = retriedOf(item) !== null;
  const open = !done && !retried && pilots === null;
  const { root, lineFocus } = useLineFocus(retried ? 'retried' : done ? item.done!.cause : null);
  const folds = useFolds();
  const folded = folds !== null && open && item.folded;
  useFoldFocus(root, item.id, folded);
  const flashed = (event: AnimationEvent) => event.target === event.currentTarget && onFlashed();
  // Folded, the box is its own one control; an archived project's takes no press (D012).
  const unfold = folded && !folds.archived ? () => folds.unfold(item.id) : null;
  const unfoldByKey = (event: KeyboardEvent) => {
    if (event.target !== event.currentTarget || (event.key !== 'Enter' && event.key !== ' ')) return;
    event.preventDefault();
    unfold?.();
  };
  return (
    <article
      ref={root}
      className={cn(
        'item',
        open ? 'open' : 'collapsed',
        folded && 'folded',
        pilots !== null && 'pilots',
        item.kind === 'confirmation' && 'confirm',
        (done || retried) && item.kind === 'work' && 'quiet',
        open && item.concept && 'concept',
        open && item.urgent && 'urgent',
        fresh && 'fresh',
        flash && 'flash',
      )}
      onAnimationEnd={flashed}
      data-testid="timeline.item"
      data-item-id={item.id}
      data-kind={item.kind}
      data-state={retried ? 'retried' : done ? 'done' : pilots !== null ? 'pilots' : 'open'}
      data-actionable={isActionable(item)}
      data-concept={item.concept}
      data-folded={folded}
      {...(unfold !== null && {
        role: 'button',
        tabIndex: 0,
        'aria-expanded': false,
        title: 'Unfold',
        onClick: unfold,
        onKeyDown: unfoldByKey,
      })}
    >
      <ProseOfContext.Provider value={item.link}>
        {done || retried ? (
          <DoneLine item={item} lineFocus={lineFocus} writes={writes} />
        ) : pilots !== null ? (
          <PilotsItem item={item} pilots={pilots} />
        ) : (
          <div inert={folded} data-testid="timeline.item.fold">
            <OpenItem item={item} lineFocus={lineFocus} writes={writes} />
          </div>
        )}
      </ProseOfContext.Provider>
    </article>
  );
}

/**
 * The keyboard focus across this browser's Retry of a job with a tile of its own, or its Close of a
 * stopped or failed work item, whose line takes the tile's place once the act lands, or of a run
 * waiting on its documents, whose line is drawn anew: onto the line's title, the link to its session
 * log, where the button had the focus as it was pressed and nothing has it once the line is drawn.
 * An act another browser made moves no focus. `line` is what the line stands for, a done item's
 * cause or a retried job's mark, none while the item is not a line.
 */
function useLineFocus(line: string | null) {
  const root = useRef<HTMLElement>(null);
  const awaited = useRef(false);
  useLayoutEffect(() => {
    if (line === null || !awaited.current) return;
    awaited.current = false;
    const focused = document.activeElement;
    if (focused === null || focused === document.body) root.current?.querySelector<HTMLElement>('a.title')?.focus();
  }, [line]);
  const lineFocus: LineFocus = {
    start: (from) => {
      awaited.current = document.activeElement === from;
    },
    land: (work) => {
      if (work === null) awaited.current = false;
    },
  };
  return { root, lineFocus };
}

/**
 * The keyboard focus across this browser's own fold and unfold of the item (F12.3), once the
 * screens have read it back: onto the box it folded, whose kind, the button pressed, takes nothing
 * now, and onto the kind of the box it unfolded. A fold another member made moves no focus, nor
 * one made while the focus stands elsewhere on the page.
 */
function useFoldFocus(root: RefObject<HTMLElement | null>, itemId: string, folded: boolean) {
  const pressedOn = useFolds()?.pressedOn;
  useLayoutEffect(() => {
    if (!pressedOn?.(itemId)) return;
    const box = root.current;
    const focused = document.activeElement;
    if (box === null || (focused !== null && focused !== document.body && !box.contains(focused))) return;
    if (folded) box.focus();
    else box.querySelector<HTMLElement>('button.kind')?.focus();
  }, [root, pressedOn, itemId, folded]);
}

function OpenItem({ item, lineFocus, writes }: { item: TimelineItem; lineFocus: LineFocus; writes: ItemWrites }) {
  if (item.kind === 'work') return <WorkItem item={item} writes={writes} lineFocus={lineFocus} />;
  if (item.form === 'wait') return <WaitItem item={item} writes={writes} />;
  if (item.form === 'debrief_notice')
    return (
      <DebriefNotice item={item} onRetry={writes.retry}>
        <Read onRead={() => writes.read(item.id)} />
      </DebriefNotice>
    );
  if (item.kind === 'confirmation') return <Confirmation item={item} writes={writes} />;
  if (item.kind === 'archive_question') return <ArchiveQuestion item={item} writes={writes} />;
  if (isCard(item)) return <DocumentCard item={item} writes={writes} />;
  if (item.kind === 'document') return <InlineDocument item={item} writes={writes} />;
  return (
    <div className="item-body">
      <ItemHead item={item} asked={blocksOf(item).some((block) => block.writer_asked)} onRetry={writes.retry} />
      <div className="item-title" title={titleOf(item)} data-testid="timeline.item.title">
        <LinkedText text={titleOf(item)} />
      </div>
      {/* The API gives every prose item but the opening its text. */}
      <ItemText body={item.body!} ask={askOf(item, writes)} />
      <Attachments item={item} />
      {item.writing && <PilotWriting />}
    </div>
  );
}

/**
 * What an open item asks, answered in place: a one-ask item's one block, Pilot's alert and its note
 * on the item at its top, as an inline document's are; a notice's Read.
 */
function askOf(item: TimelineItem, writes: ItemWrites): ReactNode {
  switch (item.kind) {
    case 'decision':
    case 'question':
    case 'action':
      return (
        <Block item={item} block={blocksOf(item)[0]} writes={writes} solo>
          {item.send_alert !== null && <SendAlert alert={item.send_alert} />}
          {item.pilots_note !== null && <DocumentNote note={item.pilots_note} />}
        </Block>
      );
    case 'notice':
      return <Read onRead={() => writes.read(item.id)} />;
    default:
      return null;
  }
}

/**
 * A notice's one button, its own state, and a debrief's notice's: nothing goes back to a session
 * (F23.1, F26.13); disabled while the project is archived, which the API refuses until Bring back
 * (D012).
 */
function Read({ onRead }: { onRead: () => Promise<void> }) {
  const { archived } = useShownProject();
  const { mark, pending } = useMarkPress(onRead);
  return (
    <div className="item-actions">
      <button type="button" className="btn btn-primary" onClick={mark} disabled={pending || archived} data-testid="timeline.item.read">
        <BusyIcon busy={pending}>
          <Check className="icon" aria-hidden="true" />
        </BusyIcon>
        Read
      </button>
    </div>
  );
}

/** The prose before the first block, the ask in that block's place, and the prose after it. */
export function ItemText({ body, ask }: { body: BodyPart[]; ask: ReactNode }) {
  const first = body.findIndex((part) => part.type === 'block');
  const lead = (first < 0 ? body : body.slice(0, first)).filter(isProse);
  const after = (first < 0 ? [] : body.slice(first + 1)).filter(isProse);
  // The lead is the body's start, prose alone: its indices are the body's.
  const openings = sectionOpenings(body);
  return (
    <>
      {lead.length > 0 && (
        <div data-testid="timeline.item.text">
          {lead.map((part, index) => (
            <Markdown key={index} text={part.markdown} section={openings.get(index)} />
          ))}
        </div>
      )}
      {ask}
      {after.map((part, index) => (
        <div key={index} className="item-after">
          <Markdown text={part.markdown} />
        </div>
      ))}
    </>
  );
}

interface Said {
  by: TimelineUser;
  words: string;
  note: string | null;
}

/**
 * A person's answer to a one-ask item, which its line shows under its title, and its note; never what Pilot did. A confirmation's Yes or
 * No is no words: only its reason is.
 */
function saidIn(item: TimelineItem): Said | null {
  if (!isOneAsk(item)) return null;
  const [block] = blocksOf(item);
  if (block === undefined || block.by === null || block.by.kind === 'agent') return null;
  const words =
    item.kind === 'confirmation' || block.answer === null
      ? ''
      : block.answer === 'deferred'
        ? // The API gives a deferred block its deferral; a title of none is the project's end.
          `Deferred to ${block.deferral!.title ?? "the project's end"}`
        : block.answer;
  if (words === '' && block.note === null) return null;
  return { by: block.by, words, note: block.note };
}

/** Where a one-ask item's answer given in the chat was recorded, which *In the chat* goes to. */
function inChatOf(item: TimelineItem) {
  if (!isOneAsk(item)) return null;
  const [block] = blocksOf(item);
  return block?.in_chat ?? null;
}

/**
 * The same line for every kind: its icon, its title, a link to what is behind it where something
 * is, its actions, its attachments' indicator and when it was done; under the title the person's
 * answer to a one-ask item with its note, the other person's after their avatar, and *In the chat*
 * after it, kept whole, where it was given in the chat; under a wait's the note Pilot closed it
 * with (F27.4), and under a work item's the reason Pilot closed it for good with. A confirmation's Yes leads it with a check, its No with a cross, both in the
 * primary as a kind's icon is (F22.5); an item done `cancelled`, of any kind, with the cancelled
 * mark, its kind's icon in the time's grey with a small cross at its foot (F13.1); and a retried
 * job's line with an orange triangle, its time when it was retried, with no Undo.
 * It does not expand. Its actions, the mark of Pilot's job on it once the job ended, Open where
 * something is behind it, Undo while the record offers it, a work item's Close while its run waits
 * on its documents (work.tsx) and the link icon and Discuss, show while the mouse is on
 * it or the focus in it, and always where nothing hovers (timeline.css, F13.8), and while the Close
 * asks; the Debrief after
 * them shows always and never moves as they show (F26.6, D158); a job not ended
 * stands at its end beside the time, shown always (F59.1). On a phone the job's mark, Open, the
 * link icon and Discuss leave it, and a tap on it anywhere but on a control of its own opens what its title
 * opens, or the menu of a line with nothing behind it (F13.9).
 */
function DoneLine(props: Omit<LineProps, 'onTap'>) {
  const { item } = props;
  const phone = usePhone();
  const openView = useOpenLine(item);
  if (!phone) return <Line {...props} />;
  return hasBehind(item) ? (
    <Line {...props} onTap={openView} />
  ) : (
    <MenuLine item={item} job={item.job} line={(onTap) => <Line {...props} onTap={onTap} />} />
  );
}

/**
 * Whether something is behind the item's line: its document, or a work item's session log (F13.3,
 * F26.6); never behind a wait's (F27.4) nor a debrief's notice's, which is its title and its time
 * (F26.13, X6).
 */
const hasBehind = (item: TimelineItem) => item.form === 'prose' || item.form === 'work';

interface MenuLineProps {
  item: TimelineItem;
  /** Pilot's job the line shows, a row of the menu. */
  job: TimelineItem['job'];
  line: (onTap: (event: MouseEvent) => void) => ReactNode;
}

/**
 * A phone's line with nothing behind it, a wait's or a debrief's notice's, or one of an item Pilot
 * is working on before its text is read: a tap on it opens the menu of its actions under it, as the mockup's `lineMenu()`
 * offers them, Pilot's job on it where one shows, *Copy link*, which stays for its check, and
 * Discuss, never Undo, and a tap on it again or
 * anywhere else closes the menu (F13.9).
 */
function MenuLine({ item, job, line }: MenuLineProps) {
  const [open, setOpen] = useState(false);
  const close = useCallback(() => setOpen(false), []);
  const anchor = useDismiss('menu', open, close);
  const discuss = useDiscuss();
  return (
    <div ref={anchor}>
      {line((event) => !onControl(event) && setOpen(!open))}
      {open && (
        <div className="line-menu" role="menu" aria-label="The line’s actions" data-testid="timeline.line.menu">
          {job !== null && <JobMenuRow job={job} onOpen={close} />}
          <LinkButton link={item.link} name={titleOf(item)} label="Copy link" role="menuitem" testId="timeline.line.menu.link" />
          <button
            type="button"
            role="menuitem"
            className="btn btn-ghost btn-sm"
            onClick={() => {
              close();
              discuss(item.link);
            }}
            data-testid="timeline.line.menu.discuss"
          >
            <MessagesSquare className="icon" aria-hidden="true" />
            Discuss
          </button>
        </div>
      )}
    </div>
  );
}

interface LineProps {
  item: TimelineItem;
  lineFocus: LineFocus;
  writes: ItemWrites;
  onTap?: (event: MouseEvent) => void;
}

function Line({ item, lineFocus, writes, onTap }: LineProps) {
  const me = usePerson();
  const phone = usePhone();
  const closes = item.work?.waiting_on_documents ?? false;
  const title = titleOf(item);
  const said = saidIn(item);
  const place = inChatOf(item);
  // A job retried is drawn from its retry; every other line is done.
  const at = retriedOf(item)?.at ?? item.done!.at;
  const job = item.job;
  const ended = job !== null && jobForm(job.work) === 'ended';
  const note = item.wait?.note ?? item.work?.note ?? null;
  return (
    <div className="line" onClick={onTap} data-testid="timeline.line">
      <LineLead item={item} />
      {hasBehind(item) ? (
        <Behind item={item} className="title" title={title} testId="timeline.line.title">
          <LinkedText text={title} nested />
        </Behind>
      ) : (
        <span className="title" title={title} data-testid="timeline.line.title">
          <LinkedText text={title} />
        </span>
      )}
      <span className="line-acts">
        {!phone && ended && <JobMark job={job} />}
        {!phone && hasBehind(item) && <Open item={item} />}
        {item.done?.undo && <Undo onUndo={() => writes.undo(item.id)} testId="timeline.line.undo" />}
        {closes && <LineClose onClose={() => writes.close(item.id)} focus={lineFocus} />}
        {!phone && <DiscussPair link={item.link} name={title} testId="timeline.line" />}
      </span>
      {item.work?.debriefed && <DebriefButton itemId={item.id} testId="timeline.line.debrief" />}
      <LineAttachments item={item} />
      {job !== null && !ended && <JobButton job={job} onRetry={writes.retry} />}
      <Time at={at} format="clock" testId="timeline.line.time" />
      {(said || place) && (
        <span className="said" data-testid="timeline.line.said">
          {said && (
            <span className="said-text" title={[said.words, said.note].filter(Boolean).join(' · ')}>
              {said.by.handle !== me.handle && <UserAvatar user={said.by} size="xs" />}
              {said.words && <LinkedText text={said.words} />}
              {said.words && said.note && ' · '}
              {said.note && (
                <span className="note" data-testid="timeline.line.note">
                  <StickyNote className="icon" aria-hidden="true" />
                  <LinkedText text={said.note} />
                </span>
              )}
            </span>
          )}
          {place && <InChatButton place={place} testId="timeline.line.in-chat" />}
        </span>
      )}
      {note !== null && (
        <span className="said" data-testid={item.form === 'wait' ? 'timeline.line.wait-note' : 'timeline.line.close-note'}>
          <span className="said-text" title={note}>
            <LinkedText text={note} />
          </span>
        </span>
      )}
    </div>
  );
}

/**
 * An item Pilot is working on, on a phone as a done line is there (F13.9): a tap on its line opens
 * its document once its text is read, else the menu of its *Copy link* and Discuss.
 */
function PilotsItem({ item, pilots }: { item: TimelineItem; pilots: PilotsWork }) {
  const phone = usePhone();
  const openView = useOpenLine(item);
  if (!phone) return <PilotsLine item={item} pilots={pilots} />;
  return item.body === null ? (
    <MenuLine item={item} job={null} line={(onTap) => <PilotsLine item={item} pilots={pilots} onTap={onTap} />} />
  ) : (
    <PilotsLine item={item} pilots={pilots} onTap={openView} />
  );
}

interface PilotsLineProps {
  item: TimelineItem;
  pilots: PilotsWork;
  onTap?: (event: MouseEvent) => void;
}

/**
 * The line of an item Pilot is working on (F13.7), as a done line is: a dashed circle in the time's
 * grey in its kind's place, the title, the file's name before the read, opening the document once
 * its text is read, its actions under the mouse, Open once its text is read, the link icon and Discuss (F13.8, F187.1),
 * what Pilot does on it, and when it was placed. It takes no answer. On a phone Open, the link
 * icon and Discuss leave it.
 */
function PilotsLine({ item, pilots, onTap }: PilotsLineProps) {
  const phone = usePhone();
  const title = titleOf(item);
  const read = item.body !== null;
  return (
    <div className="line" onClick={onTap} data-testid="timeline.line">
      <span className="kind-icon" title="Pilot is working on it" data-testid="timeline.line.kind">
        <CircleDashed className="icon" aria-hidden="true" />
      </span>
      {read ? (
        <Behind item={item} className="title" title={title} testId="timeline.line.title">
          <LinkedText text={title} nested />
        </Behind>
      ) : (
        <span className="title" title={title} data-testid="timeline.line.title">
          <LinkedText text={title} />
        </span>
      )}
      <span className="line-acts">
        {!phone && read && <Open item={item} />}
        {!phone && <DiscussPair link={item.link} name={title} testId="timeline.line" />}
      </span>
      <span className="pilots-slot">
        <PilotsButton pilots={pilots} testId="timeline.line.pilots" />
      </span>
      <Time at={item.created_at} format="clock" testId="timeline.line.time" />
    </div>
  );
}

/** The line's icon: its kind's, a cancelled item's mark, a confirmation's answer, or a retried job's triangle. */
function LineLead({ item }: { item: TimelineItem }) {
  if (retriedOf(item) !== null) {
    return (
      <span className="kind-icon retried" title="Retried as a new job" data-testid="timeline.line.kind">
        <TriangleAlert className="icon" aria-hidden="true" />
      </span>
    );
  }
  const { icon: Icon } = kindOf(item);
  if (item.done?.cause === 'cancelled') {
    return (
      <span className="kind-icon cancelled" title="Cancelled" data-testid="timeline.line.kind">
        <CancelledMark icon={Icon} />
      </span>
    );
  }
  const answer = item.kind === 'confirmation' ? blocksOf(item)[0].answer : null;
  if (answer === 'Yes' || answer === 'No') {
    const Answer = answer === 'Yes' ? Check : X;
    return (
      <span className="kind-icon" title={answer} data-testid="timeline.line.kind">
        <Answer className="icon" aria-hidden="true" />
      </span>
    );
  }
  return (
    <span className="kind-icon" data-testid="timeline.line.kind">
      <Icon className="icon" aria-hidden="true" />
    </span>
  );
}

/**
 * Open: what is behind the line (F13.3, F26.6).
 */
function Open({ item }: { item: TimelineItem }) {
  const work = item.kind === 'work';
  return (
    <Behind
      item={item}
      className="btn btn-ghost btn-sm btn-icon"
      title={work ? 'Open the session log' : 'Open the document'}
      label="Open"
      testId="timeline.line.open"
    >
      {work ? <ScrollText className="icon" aria-hidden="true" /> : <FileText className="icon" aria-hidden="true" />}
    </Behind>
  );
}

interface BehindProps {
  item: TimelineItem;
  className: string;
  title: string;
  label?: string;
  testId: string;
  children: ReactNode;
}

/**
 * A link to what is behind a line: the item's document, at the document's address (F13.3); a work
 * item's session log, at its session's (F26.6).
 */
function Behind({ item, className, title, label, testId, children }: BehindProps) {
  const { address } = useShownProject();
  const replace = useTabReplace();
  const shared = { replace, className, title, 'aria-label': label, 'data-testid': testId };
  return item.kind === 'work' ? (
    <Link to="/projects/$address/sessions/$sessionId" params={{ address, sessionId: item.id }} {...shared}>
      {children}
    </Link>
  ) : (
    <Link to="/projects/$address/documents/$documentId" params={{ address, documentId: item.id }} {...shared}>
      {children}
    </Link>
  );
}

/** A tap on the line, on a phone: what its title opens, unless the tap is on a control of its own (F13.9). */
function useOpenLine(item: TimelineItem) {
  const { address } = useShownProject();
  const navigate = useNavigate();
  return (event: MouseEvent) => {
    if (onControl(event)) return;
    if (item.kind === 'work') {
      void navigate({ to: '/projects/$address/sessions/$sessionId', params: { address, sessionId: item.id } });
    } else {
      void navigate({ to: '/projects/$address/documents/$documentId', params: { address, documentId: item.id } });
    }
  };
}

/** Undo, whoever answered, until a session has taken the answer (F14.1): in a done line, and in an opened document's head (F28.10). */
export function Undo({ onUndo, testId }: { onUndo: () => Promise<void>; testId: string }) {
  const { mark, pending } = useMarkPress(onUndo);
  return (
    <button
      type="button"
      className="btn btn-ghost btn-sm btn-icon"
      onClick={mark}
      disabled={pending}
      title="Undo, until a session has taken it"
      aria-label="Undo"
      data-testid={testId}
    >
      <BusyIcon busy={pending}>
        <Undo2 className="icon" aria-hidden="true" />
      </BusyIcon>
    </button>
  );
}
