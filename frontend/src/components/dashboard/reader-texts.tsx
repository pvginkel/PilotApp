/**
 * What stands under a call's bar in the reader (F165.4; the mockup's `reader.js`), from what
 * `lib/dashboard/reader-texts.ts` says of its texts: what came in since the call before, then what the call
 * put out, and after the last call what followed it. A message is in the chat's bubble, who sent it over it
 * where no person did; one a person sent in one of Pilot's chats is drawn as the chat draws theirs. A tool's
 * result stands under what its call was given, an error's told in the danger colour. The agent's words are
 * prose, its thinking muted. A tool call, and what Claude Code added, are one muted line each, which opens
 * to the whole of it. A call that started a sub-agent reads that conversation, its line carrying the
 * transcript's sign. What no agent said folds where it is long, a message, a result, thinking and an entry of
 * the harness's (`reader-fold.tsx`); the agent's words stand whole, but in a conversation of so much text
 * that they come as they open (F154.7), where those the server cut fade out at their foot.
 *
 * A transcript's text is data: nothing of it is run or fetched, and what is no prose is shown as written.
 */

import { useContext, type ReactNode } from 'react';
import { QuoteLine } from '@/components/chat/quote-chip';
import { Avatar } from '@/components/shared/avatar';
import { Markdown } from '@/components/shared/markdown';
import { ReaderOpenedContext, useTextFold, type TextFold } from '@/hooks/use-reader-folds';
import { usePerson } from '@/hooks/use-self';
import { leadQuotes } from '@/lib/chat/quotes';
import { dayTimeSeconds } from '@/lib/dashboard/dates';
import { parted, type FoldKind } from '@/lib/dashboard/reader-folds';
import { followed, putOut, received, type CallTexts, type CameIn, type ImageShown, type Place, type PutOut } from '@/lib/dashboard/reader-texts';
import { sizeOf } from '@/lib/file-size';
import { cn } from '@/lib/utils';
import { EventSign, SIGN_SMALL } from './event-sign';
import { Folded, FoldTitle, FoldToggle, OpenedLine } from './reader-fold';
import { TranscriptProse } from './reader-prose';

interface CallBodyProps {
  /** The texts of the call before, whose tools' results came in with this one; none where there is none, or they have not come. */
  before: CallTexts | undefined;
  own: CallTexts | undefined;
  /** What stands for its own while they have not come. */
  absent: string;
  /** What stands over what followed the call, the conversation's last; none on any other. */
  after: string | null;
  zone: string;
  /** Reads the conversation of a sub-agent the call started. */
  onRead: (conversation: string) => void;
}

export function CallBody({ before, own, absent, after, zone, onRead }: CallBodyProps) {
  if (own === undefined) {
    return (
      <div className="rd-body absent" data-testid="dashboard.reader.call.absent">
        <p className="rd-quiet">{absent}</p>
      </div>
    );
  }
  const tail = after === null ? [] : followed(own);
  return (
    <div className="rd-body" data-testid="dashboard.reader.call.texts">
      {received(before, own).map((came) => (
        <Came key={came.key} came={came} zone={zone} />
      ))}
      {!own.held && <p className="rd-quiet">The transcript does not hold this call</p>}
      {putOut(own).map((out) => (
        <Put key={out.key} out={out} onRead={onRead} />
      ))}
      {tail.length > 0 && (
        <div className="rd-gap" data-testid="dashboard.reader.after">
          <span className="words">{after}</span>
        </div>
      )}
      {tail.map((came) => (
        <Came key={came.key} came={came} zone={zone} />
      ))}
    </div>
  );
}

function Came({ came, zone }: { came: CameIn; zone: string }) {
  switch (came.kind) {
    case 'message':
      return <Message message={came} zone={zone} />;
    case 'result':
      return (
        <Block
          textKey={came.key}
          kind="result"
          className={cn('rd-result', came.error && 'err')}
          text={came.text}
          cut={came.cut}
          size={came.size}
          images={came.images}
          title={
            <>
              {came.error && <span className="error">Error</span>}
              <span className="name">{came.tool}</span>
              <span className="given" title={came.given}>
                {came.given}
              </span>
            </>
          }
          testId="dashboard.reader.result"
        />
      );
    case 'interrupted':
      return (
        <p className="rd-own rd-interrupted" data-testid="dashboard.reader.interrupted">
          <EventSign kind="interrupt" isError={false} size={SIGN_SMALL} />
          <span>
            <b>Interrupted</b>
            {came.duringTool && ' during a tool use'}
          </span>
        </p>
      );
    case 'said':
      return (
        <p className={cn('rd-own', came.failed && 'failed')} data-testid="dashboard.reader.said">
          <b>Claude Code</b> {came.text}
        </p>
      );
    case 'harness':
      return (
        <OpenedLine textKey={came.key} className="rd-harness" title="What Claude Code added to the request: attachments, its own lines, its notices" line={`Harness: ${came.line}`} testId="dashboard.reader.harness">
          <div className="rd-entries">
            {came.entries.map(({ key, title, ...entry }) => (
              <Block key={key} textKey={key} kind="entry" {...entry} title={<span className="name">{title}</span>} testId="dashboard.reader.harness.entry" />
            ))}
          </div>
        </OpenedLine>
      );
    default: {
      const unknown: never = came;
      return unknown;
    }
  }
}

function Put({ out, onRead }: { out: PutOut; onRead: CallBodyProps['onRead'] }) {
  switch (out.kind) {
    case 'text':
      return <Says out={out} />;
    case 'thinking':
      return out.text === null ? (
        <p className="rd-quiet" data-testid="dashboard.reader.thinking">
          Thinking, not recorded
        </p>
      ) : (
        <Block textKey={out.key} kind="thinking" className="rd-thinking" text={out.text} cut={out.cut} title={<span className="name">Thinking</span>} testId="dashboard.reader.thinking" />
      );
    case 'tool': {
      const { conversation } = out;
      const line = (
        <>
          <span className="name">{out.tool}</span>
          <span className="given">{out.given}</span>
        </>
      );
      return (
        <OpenedLine textKey={out.key} cut={out.cut} className="rd-tool" title="The tool call: all it was given" line={line} onRead={conversation === null ? undefined : () => onRead(conversation)} testId="dashboard.reader.tool">
          <div className="rd-under rd-written">{out.whole}</div>
        </OpenedLine>
      );
    }
    default: {
      const unknown: never = out;
      return unknown;
    }
  }
}

interface BlockProps {
  textKey: string;
  kind: Exclude<FoldKind, 'message'>;
  className?: string;
  title: ReactNode;
  /** Its text, as written; '' where it has none. */
  text: string;
  cut: Place | null;
  size?: string | null;
  images?: readonly ImageShown[];
  testId: string;
}

/** A block: its title, its text under it folded to its first lines, and the images that stood in it. */
function Block({ textKey, kind, className, title, text, cut, size, images = [], testId }: BlockProps) {
  const [first, rest] = parted(text, kind);
  const fold = useTextFold(textKey, text === '' ? null : kind, cut, rest !== null);
  return (
    <div className={cn('rd-block', className)} data-testid={testId}>
      <FoldTitle fold={fold} size={size}>
        {title}
      </FoldTitle>
      {text !== '' && <Folded fold={fold} kind={kind} cut={cut !== null} first={first} rest={rest} className={cn('rd-under', kind !== 'thinking' && 'rd-written')} />}
      <Images images={images} className="rd-under" />
    </div>
  );
}

type Says = Extract<PutOut, { kind: 'text' }>;

/** The agent's words, whole. */
function Says({ out }: { out: Says }) {
  return useContext(ReaderOpenedContext)!.follow ? <TranscriptProse text={out.text} className="rd-says" /> : <SaysAtFirst out={out} />;
}

/** The agent's words in a conversation whose texts come as they open: all of them, or what the server gave of them at first, which opens at its foot. */
function SaysAtFirst({ out: { key, text, cut } }: { out: Says }) {
  const fold = useTextFold(key, null, cut, false);
  return <Folded fold={fold} kind={null} cut={cut !== null} first={<TranscriptProse text={text} />} alone className="rd-says" />;
}

/** The images that stood in a text, each what it was. */
function Images({ images, className }: { images: readonly ImageShown[]; className?: string }) {
  return images.map(({ media_type: type, size }, index) => (
    <div key={index} className={cn('rd-image', className)} data-testid="dashboard.reader.image">
      Image: {type}, {sizeOf(size)}
    </div>
  ));
}

function Message({ message, zone }: { message: Extract<CameIn, { kind: 'message' }>; zone: string }) {
  const { key, at, sender, person, text, cut, images } = message;
  const exact = dayTimeSeconds(at, zone);
  const fold = useTextFold(key, text === '' ? null : 'message', cut, false);
  return (
    <section className="rd-message" data-testid="dashboard.reader.message">
      {sender !== null && (
        <div className="rd-sender" data-testid="dashboard.reader.message.sender">
          {sender}
        </div>
      )}
      {person !== null && <PersonWords text={text} fold={fold} cut={cut !== null} />}
      {person === null && text !== '' && (
        <Bubble fold={fold} cut={cut !== null}>
          <TranscriptProse text={text} typed />
        </Bubble>
      )}
      <Images images={images} />
      <div className="rd-message-end">
        {person !== null && <PersonName handle={person} />}
        <time title={exact}>{exact.slice(-'HH:MM:SS'.length, -':SS'.length)}</time>
        <FoldToggle fold={fold} />
        {person !== null && <PersonAvatar handle={person} />}
      </div>
    </section>
  );
}

/** A message's words in the chat's bubble, folded in it where they are long. */
function Bubble({ fold, cut, children }: { fold: TextFold; cut: boolean; children: ReactNode }) {
  return (
    <div className="rd-bubble" data-testid="dashboard.reader.message.text">
      <Folded fold={fold} kind="message" cut={cut} first={children} />
    </div>
  );
}

/** What a person sent in one of Pilot's chats, as the chat draws it (`person-message.tsx`): the quotes an old message opens with over it, its links the record's. */
function PersonWords({ text, fold, cut }: { text: string; fold: TextFold; cut: boolean }) {
  const { lead, rest } = leadQuotes(text);
  return (
    <>
      {lead.map((quote, index) => (
        <QuoteLine key={index} quote={quote} />
      ))}
      {rest !== '' && (
        <Bubble fold={fold} cut={cut}>
          <Markdown text={rest} className="wrap-anywhere [&_a:not(.ref)]:underline" typed />
        </Bubble>
      )}
    </>
  );
}

/** Another person's handle, as the chat names them; none for the person signed in. */
function PersonName({ handle }: { handle: string }) {
  return usePerson().handle === handle ? null : <span data-testid="dashboard.reader.message.person">{handle}</span>;
}

function PersonAvatar({ handle }: { handle: string }) {
  const me = usePerson();
  return <Avatar who={me.handle === handle ? { name: me.name, initials: me.initials, slot: me.avatar_slot } : { name: handle, initials: null, slot: null }} size="xs" />;
}
