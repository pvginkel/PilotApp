/**
 * A block (F31), in a panel of its own under the prose that asks, in a one-ask item and in a
 * document alike: a decision's options, a question's field, an action's paste-back and buttons, a
 * confirmation's proposal over Yes and No. Its head names its kind in a document, where the item's head does
 * not, the auto pilot mark beside it on a confirmation the switch would answer (F4.4), then, where
 * Pilot asked the registered document's writer about it, "Pilot asked the writer", a button that
 * opens the document at the questions and the reply (F52.2; writer-asked.tsx); answered,
 * the head has a chevron where it opens, Answered, and when and by whom, Pilot's mark on a block
 * Pilot settled (F31.1, F31.3), *In the chat* before them on an answer given in the
 * chat, going to its message (F42.3). An answer that is not a person's, and every
 * answer in a done item, reads closed: the answer only, which opens, as the chevron does, to the
 * block's controls, live while the item is not done (F31.2); a done question has no chevron, since
 * it opens to nothing more than its answer. In a document its head has the link icon and Discuss,
 * quoting the block (F187.1, F39.1), left of when and by whom it was answered, so that nothing moves
 * as they show: off a phone on the block's hover or keyboard focus, taking no room until then, on a
 * phone always (F187.2); a one-ask item's are its head's, quoting the item. A deferred block reads "Deferred to
 * <task>", or to the project's end, its note under it; opened, its controls, nothing chosen, stand
 * under that line (F31.4). A note sits under its answer with its icon (F17.4). Gone to at its
 * address, it flashes (F97). In an archived project its controls stand disabled, which the API
 * refuses until Bring back (D012), and so do they in a document that is Pilot's, opened (F28.9).
 * A block Pilot's work holds, inside a document that is the person's, is its section's line (F31.7;
 * held.tsx), its controls under it, once opened, taking nothing, as the API refuses them (DB 295).
 * A block of a project's own document, the handbook or
 * `project.md`, has no item, and in the overlay reads only (D1): every answer closed, with no
 * chevron and no Discuss, and an unanswered block open, its controls standing disabled. An action
 * Pilot claimed is open until its Done, its controls a person's while no work holds it; one Pilot's
 * work handed back reads no claim, its head, drawn in a one-ask item too, saying Pilot's work left it
 * undone (F21.6). A draft's
 * block in the Draft tab is answered in place, as a document's is (F47.4), its Discuss quoting it
 * into the definition chat (F39.1). A one-ask item's block is answered on its Send (F32.3),
 * wherever it is drawn, on the timeline or in the item's tab or view: a press on a
 * decision's row, a confirmation's Yes or No or an action's option only chooses, the choice kept in
 * the browser (use-choice.ts), and the block's one Send sends it; a question's Send and an
 * action's Done are that one control already. Where the item's close starts Pilot's work, as the
 * server reads it, that control's icon is the job's mark under the mouse (F59.3); no option row, no
 * Yes or No, and no answer inside a document carries it. Pilot's note on a block that is the
 * person's stands between its head and its controls, wherever an item's block is drawn but on a
 * confirmation; none on a block Pilot's work holds or Pilot answered, in a document that is Pilot's,
 * in the draft or in a project's own document (F168.1; pilots-note.tsx), its button taking what
 * it suggests while the block takes an answer (F168.2; take-note.ts), the field it fills taking the
 * focus in the drawing pressed (taken-focus.ts), and on an open action the button that starts the
 * work it offers until that is taken (F168.7). Over Pilot's note on a one-ask item's block, at the
 * top of its panel on the timeline, stand Pilot's alert and its note on the item (F168.6, F168.5;
 * item.tsx).
 */

import { useContext, useState, type ReactNode } from 'react';
import { Check, ChevronDown, ChevronUp } from 'lucide-react';
import { DiscussPair } from '@/components/chat/discuss-button';
import { InChatButton } from '@/components/chat/in-chat-button';
import { Avatar } from '@/components/shared/avatar';
import { Time } from '@/components/shared/time';
import { ActionAnswer } from '@/components/timeline/action';
import { AutopilotMark } from '@/components/timeline/autopilot-mark';
import { ConfirmAnswer } from '@/components/timeline/confirm-answer';
import { DecisionOptions, EXPAND } from '@/components/timeline/decision';
import { blockKey, useBlockFlash } from '@/components/timeline/flash';
import { HeldBody, HeldLine, type Hold } from '@/components/timeline/held';
import { blockKindOf, isOneAsk } from '@/components/timeline/kinds';
import { LockedContext } from '@/components/timeline/locked';
import { autopilotMayTake } from '@/components/timeline/may-take';
import { PilotsNote, type PilotsNoteData } from '@/components/timeline/pilots-note';
import { QuestionAnswer } from '@/components/timeline/question';
import { Deferral } from '@/components/timeline/said';
import { SectionsContext } from '@/components/timeline/sections';
import { takeOf } from '@/components/timeline/take-note';
import { TakenFocusContext, type FocusAsk } from '@/components/timeline/taken-focus';
import { UserAvatar } from '@/components/timeline/user-avatar';
import { WriterAsked } from '@/components/timeline/writer-asked';
import { useAnswer, type Answering } from '@/hooks/use-answer';
import { useChoice, useNoChoice } from '@/hooks/use-choice';
import type { AnswerWrites, ItemWrites } from '@/hooks/use-item-writes';
import { useShownProject } from '@/hooks/use-project-address';
import { DEFERRED, isAnswered, titleOf, type Block as BlockData, type BodyPart, type TimelineItem } from '@/hooks/use-timeline';
import { cn } from '@/lib/utils';

interface BlockProps {
  item: TimelineItem;
  block: BlockData;
  writes: ItemWrites;
  /** A one-ask item's one block, whose kind the item's head names. */
  solo?: boolean;
  /** Its own section's parts in their order, itself among them, which its line folds while it is held. */
  section?: BodyPart[];
  /** What stands over Pilot's note on it, a one-ask item's alert and its note on the item, on the timeline. */
  children?: ReactNode;
}

/** An item's block, answered through its item. */
export function Block({ item, block, writes, solo = false, section = [{ type: 'block', block }], children }: BlockProps) {
  const { archived, autopilotOff } = useShownProject();
  const answering = useAnswer(
    (body) => writes.answer(item.id, block.id, body),
    (body) => writes.done(item.id, block.id, body),
  );
  const locked = useContext(LockedContext);
  const flash = useBlockFlash(item.id, block.id);
  useNoChoice(isOneAsk(item) && item.done !== null ? blockKey(item.id, block.id) : null);
  const sections = useContext(SectionsContext);
  // Closed by its chevron after it was opened, by a click, a segment or its address.
  const [shut, setShut] = useState(false);
  const key = blockKey(item.id, block.id);
  const shown = sections.opened.has(key) && !shut;
  const toggle = () => {
    if (shown) {
      setShut(true);
      return;
    }
    sections.open(key);
    setShut(false);
  };
  // A document that is Pilot's draws every block whole (F28.9).
  const held = block.held === null || locked ? null : { hold: block.held, section, shown, onToggle: toggle };
  // Pilot's note shows on a block that is the person's, and never on a confirmation (F168.1).
  const pilots = locked || block.held !== null || (isAnswered(block) && block.by?.kind === 'agent');
  return (
    <BlockPanel
      field={key}
      block={block}
      solo={solo}
      mayTake={autopilotMayTake(item, block, autopilotOff)}
      answering={answering}
      choosing={isOneAsk(item) && item.done === null}
      starts={isOneAsk(item) && item.close_starts_work}
      settled={item.done !== null}
      disabled={archived || locked || block.held !== null}
      thing={solo || block.link === null ? null : { link: block.link, name: blockName(block, titleOf(item)) }}
      asked={block.writer_asked && !solo ? item.id : null}
      flash={flash}
      held={held}
      note={item.kind === 'confirmation' || pilots ? null : block.pilots_note}
      onOffer={(noteId) => writes.offer(item.id, block.id, noteId)}
      over={children}
    />
  );
}

/**
 * A block of a project's own document, the handbook or `project.md`, which no item holds; read only
 * (D1).
 */
export function DocumentBlock({ document, block }: { document: string; block: BlockData }) {
  return (
    <BlockPanel
      field={blockKey(document, block.id)}
      block={block}
      solo={false}
      mayTake={false}
      answering={null}
      choosing={false}
      starts={false}
      settled={false}
      disabled
      thing={null}
      asked={null}
      flash={null}
      held={null}
      note={null}
      onOffer={null}
    />
  );
}

interface DraftBlockProps {
  projectId: string;
  block: BlockData;
  /** The draft's title, a block's name's where its section has no heading. */
  title: string;
  flash: Flash;
  writes: AnswerWrites;
}

/** A block of a draft's `project.md`, in the Draft tab: answered in place (F47.4). */
export function DraftBlock({ projectId, block, title, flash, writes }: DraftBlockProps) {
  const answering = useAnswer(
    (body) => writes.answer(block.id, body),
    (body) => writes.done(block.id, body),
  );
  const { archived } = useShownProject();
  return (
    <BlockPanel
      field={blockKey(`${projectId}/project.md`, block.id)}
      block={block}
      solo={false}
      mayTake={false}
      answering={answering}
      choosing={false}
      starts={false}
      settled={false}
      disabled={archived}
      thing={block.link === null ? null : { link: block.link, name: blockName(block, title) }}
      asked={null}
      flash={flash}
      held={null}
      note={null}
      onOffer={null}
    />
  );
}

type Flash = ReturnType<typeof useBlockFlash>;

/** A thing's link and its name, which its link icon and Discuss carry. */
interface Quoted {
  link: string;
  name: string;
}

/** A block's name, as a link to it is drawn: its section's heading, else its document's title and its id (F186.3). */
const blockName = (block: BlockData, title: string) => block.section?.heading ?? `${title} · ${block.id}`;

/** A held block's line: what holds it, its section, and whether the section stands open under it. */
interface Held {
  hold: Hold;
  section: BodyPart[];
  shown: boolean;
  onToggle: () => void;
}

/** What a read-only block's controls take, which stand disabled. */
const unanswerable = (): never => {
  throw new Error('A read-only block takes no answer');
};

interface BlockPanelProps {
  /** The block's key, `<item>/<block>` or `<document>/<block>`: its fields keep their unsent words under it. */
  field: string;
  block: BlockData;
  solo: boolean;
  /** Its head carries the auto pilot mark. */
  mayTake: boolean;
  /** How it takes an answer; none where it is read only. */
  answering: Answering | null;
  /** It is an open one-ask item's: a press chooses, and its Send answers (F32.3). */
  choosing: boolean;
  /** The press that closes its one-ask item, its Send or its Done, starts Pilot's work (F59.3). */
  starts: boolean;
  /** Its item is done. */
  settled: boolean;
  /** Its controls stand and take nothing. */
  disabled: boolean;
  /** The full link and the name its head's link icon and Discuss carry; none where its head has neither. */
  thing: Quoted | null;
  /** The document its head's mark opens at the questions to its writer; none where it carries no mark. */
  asked: string | null;
  flash: Flash | null;
  /** Its line, where Pilot's work holds it inside a document that is the person's; none otherwise. */
  held: Held | null;
  /** Pilot's note on it, where it shows (F168.1); none otherwise. */
  note: PilotsNoteData | null;
  /** Writes that its note's offer, the note's id its own, is taken; none where no item holds it. */
  onOffer: ((noteId: number) => Promise<void>) | null;
  /** What stands over Pilot's note on it: a one-ask item's alert and its note on the item. */
  over?: ReactNode;
}

export function BlockPanel({ field, block, solo, mayTake, answering, choosing, starts, settled, disabled, thing, asked, flash, held, note, onOffer, over }: BlockPanelProps) {
  const [opened, setOpened] = useState(false);
  // Its note's latest take's ask for the focus, on the field it filled.
  const [focusing, setFocusing] = useState<FocusAsk | null>(null);
  const kept = useChoice(field);
  const choice = choosing ? kept : null;
  const saving = answering?.saving ?? null;
  const answer = answering?.answer ?? unanswerable;
  const answered = isAnswered(block);
  const closable = answered && (answering === null || block.by?.kind !== 'person' || settled);
  const closed = closable && !opened;
  const deferred = saving === null && block.answer === DEFERRED;
  const live = !settled && saving === null;
  const off = disabled || answering === null;
  const own = deferred ? null : block.answer;
  const undone = block.claim?.undone ?? false;
  // A done question opens to nothing more than its answer.
  const opens = closable && answering !== null && !(settled && block.kind === 'question');
  const take = note === null || answering === null || disabled || !live ? null : takeOf({ field, block, note, answer: answering.answer, choice, focus: (into) => setFocusing({ field: into }) });
  // The API takes an offer on an open action alone, once (DB 629).
  const offer = note === null || note.offer === null || note.offer_taken || answered || disabled || !live ? null : onOffer;

  const controls = () => {
    if (block.confirmation) {
      return (
        <ConfirmAnswer
          field={field}
          block={block}
          bare={solo}
          saving={saving}
          closed={closed}
          opens={opens}
          live={live}
          settled={settled}
          disabled={off}
          onAnswer={answer}
          choice={choice}
          starts={starts}
        />
      );
    }
    switch (block.kind) {
      case 'decision':
        return (
          <DecisionOptions
            field={field}
            block={block}
            chosen={saving === null ? own : saving.answer}
            saving={saving !== null}
            closed={closed}
            live={live}
            settled={settled}
            disabled={off}
            onOpen={answering === null ? null : () => setOpened(true)}
            onAnswer={answer}
            choice={choice}
            starts={starts}
          />
        );
      case 'question':
        return (
          <QuestionAnswer
            field={field}
            block={block}
            saving={saving}
            closable={closable}
            closed={closed}
            live={live}
            disabled={off}
            onAnswer={answer}
            starts={starts}
          />
        );
      case 'action':
        return (
          <ActionAnswer
            field={field}
            block={block}
            claimed={!undone && held === null}
            saving={saving}
            closable={closable}
            closed={closed}
            live={live}
            settled={settled}
            disabled={off}
            onAnswer={answer}
            onDone={answering?.done ?? unanswerable}
            choice={choice}
            starts={starts}
          />
        );
      default: {
        const unknown: never = block.kind;
        throw new Error(`A block of kind ${String(unknown)} has no controls`);
      }
    }
  };

  if (held !== null) {
    return (
      <section
        className={cn('block held', flash?.flashing && 'flash')}
        onAnimationEnd={flash?.onAnimationEnd}
        data-testid="timeline.block"
        data-block-id={block.id}
      >
        <HeldLine block={block} hold={held.hold} shown={held.shown} onToggle={held.onToggle} />
        {held.shown && <HeldBody section={held.section} controls={controls()} />}
      </section>
    );
  }

  return (
    <section
      className={cn('block', solo && 'solo', answered ? 'answered' : 'open', flash?.flashing && 'flash')}
      onAnimationEnd={flash?.onAnimationEnd}
      data-testid="timeline.block"
      data-block-id={block.id}
      data-closed={closed}
    >
      {(answered || !solo || undone) && (
        <BlockHead
          block={block}
          mayTake={mayTake}
          asked={asked}
          undone={undone}
          answered={answered}
          closed={closed}
          onToggle={opens ? () => setOpened(!opened) : null}
          thing={thing}
        />
      )}
      {over}
      {note !== null && <PilotsNote note={note} answered={answered} take={take} onOffer={offer} />}
      <div className="block-controls">
        {deferred && <Deferral block={block} />}
        {!(closed && deferred) && <TakenFocusContext value={focusing}>{controls()}</TakenFocusContext>}
      </div>
    </section>
  );
}

interface BlockHeadProps {
  block: BlockData;
  mayTake: boolean;
  /** The document its mark opens at the questions to its writer, where Pilot asked the writer about it. */
  asked: string | null;
  /** Pilot's work on its claim left it undone (F21.6). */
  undone: boolean;
  answered: boolean;
  closed: boolean;
  /** Toggles a closed answer open and closed again; none where it stays as it is. */
  onToggle: (() => void) | null;
  thing: Quoted | null;
}

function BlockHead({ block, mayTake, asked, undone, answered, closed, onToggle, thing }: BlockHeadProps) {
  const { icon: Icon, label } = blockKindOf(block);
  const toggle = closed ? EXPAND : 'Show only the answer';
  return (
    <div className="block-head" data-testid="timeline.block.head">
      <span className="kind" data-testid="timeline.block.kind">
        <Icon className="icon" aria-hidden="true" />
        {label}
      </span>
      {mayTake && <AutopilotMark testId="timeline.block.autopilot-mark" />}
      {asked !== null && <WriterAsked documentId={asked} testId="timeline.block.writer-asked" />}
      {/* The API names the work item of every claim it hands back. */}
      {undone && (
        <span
          className="pilot-mark undone"
          title={`${block.claim!.work!.title} ended without doing it: it is yours again`}
          data-testid="timeline.block.undone"
        >
          <Avatar who="pilot" size="xs" />
          Pilot’s work left it undone
        </span>
      )}
      {onToggle !== null && (
        <button
          type="button"
          className="btn btn-ghost btn-icon toggle"
          onClick={onToggle}
          title={toggle}
          aria-label={toggle}
          aria-expanded={!closed}
          data-testid="timeline.block.toggle"
        >
          {closed ? <ChevronDown className="icon" aria-hidden="true" /> : <ChevronUp className="icon" aria-hidden="true" />}
        </button>
      )}
      {answered && (
        <span className="chip" title="Answered" data-testid="timeline.block.answered">
          <Check className="icon" aria-hidden="true" />
          <span className="chip-label">Answered</span>
        </span>
      )}
      <span className="grow" />
      {thing !== null && (
        <DiscussPair
          link={thing.link}
          name={thing.name}
          title="Discuss: quote this block into the project’s chat"
          className="block-pair"
          testId="timeline.block"
        />
      )}
      {answered && (
        <span className="who" data-testid="timeline.block.who">
          {block.in_chat !== null && <InChatButton place={block.in_chat} testId="timeline.block.in-chat" />}
          {block.at !== null && <Time at={block.at} format="clock" testId="timeline.block.time" />}
          {block.by !== null && <UserAvatar user={block.by} size="xs" />}
        </span>
      )}
    </div>
  );
}
