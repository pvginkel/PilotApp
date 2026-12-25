/**
 * What stands under a call's bar in the reader (F165.4; the mockup's `reader.js`), from what
 * `lib/dashboard/reader-texts.ts` says of its texts: what came in since the call before, then what the call
 * put out, and after the last call what followed it. A message is in the chat's bubble, who sent it over it
 * where no person did; one a person sent in one of Pilot's chats is drawn as the chat draws theirs. A tool's
 * result stands under what its call was given, an error's told in the danger colour. The agent's words are
 * prose, its thinking muted. A tool call, and what Claude Code added, are one muted line each, which opens
 * to the whole of it; closed, the browser's search still finds it, and opens it. A call that started a
 * sub-agent reads that conversation, its line carrying the transcript's sign.
 *
 * A transcript's text is data: nothing of it is run or fetched, and what is no prose is shown as written.
 */

import { useCallback, useEffect, useRef, useState, type ReactNode, type RefCallback } from 'react';
import { ChevronRight } from 'lucide-react';
import { QuoteLine } from '@/components/chat/quote-chip';
import { Avatar } from '@/components/shared/avatar';
import { Markdown } from '@/components/shared/markdown';
import { usePerson } from '@/hooks/use-self';
import { leadQuotes } from '@/lib/chat/quotes';
import { dayTimeSeconds } from '@/lib/dashboard/dates';
import { followed, putOut, received, type CallTexts, type CameIn, type ImageShown, type PutOut } from '@/lib/dashboard/reader-texts';
import { sizeOf } from '@/lib/file-size';
import { cn } from '@/lib/utils';
import { EventSign, SIGN_SMALL } from './event-sign';
import { TranscriptProse } from './reader-prose';
import { TranscriptSign } from './transcript-sign';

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
        <div className={cn('rd-block rd-result', came.error && 'err')} data-testid="dashboard.reader.result">
          <div className="rd-head">
            {came.error && <span className="error">Error</span>}
            <span className="name">{came.tool}</span>
            <span className="given" title={came.given}>
              {came.given}
            </span>
          </div>
          {came.text.trim() !== '' && <div className="rd-under rd-written">{came.text}</div>}
          <Images images={came.images} className="rd-under" />
        </div>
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
        <Opened className="rd-harness" title="What Claude Code added to the request: attachments, its own lines, its notices" line={`Harness: ${came.line}`} testId="dashboard.reader.harness">
          <div className="rd-entries">
            {came.entries.map(({ key, title, text, images }) => (
              <div key={key} className="rd-block" data-testid="dashboard.reader.harness.entry">
                <div className="rd-head">
                  <span className="name">{title}</span>
                </div>
                {text !== null && text.trim() !== '' && <div className="rd-under rd-written">{text}</div>}
                <Images images={images} className="rd-under" />
              </div>
            ))}
          </div>
        </Opened>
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
      return <TranscriptProse text={out.text} className="rd-says" />;
    case 'thinking':
      return out.text === null ? (
        <p className="rd-quiet" data-testid="dashboard.reader.thinking">
          Thinking, not recorded
        </p>
      ) : (
        <div className="rd-block rd-thinking" data-testid="dashboard.reader.thinking">
          <div className="rd-head">
            <span className="name">Thinking</span>
          </div>
          <div className="rd-under">{out.text}</div>
        </div>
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
        <Opened className="rd-tool" title="The tool call: all it was given" line={line} onRead={conversation === null ? undefined : () => onRead(conversation)} testId="dashboard.reader.tool">
          <div className="rd-under rd-written">{out.whole}</div>
        </Opened>
      );
    }
    default: {
      const unknown: never = out;
      return unknown;
    }
  }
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
  const { at, sender, person, text, images } = message;
  const exact = dayTimeSeconds(at, zone);
  return (
    <section className="rd-message" data-testid="dashboard.reader.message">
      {sender !== null && (
        <div className="rd-sender" data-testid="dashboard.reader.message.sender">
          {sender}
        </div>
      )}
      {person !== null && <PersonWords text={text} />}
      {person === null && text !== '' && (
        <Bubble>
          <TranscriptProse text={text} typed />
        </Bubble>
      )}
      <Images images={images} />
      <div className="rd-message-end">
        {person !== null && <PersonName handle={person} />}
        <time title={exact}>{exact.slice(-'HH:MM:SS'.length, -':SS'.length)}</time>
        {person !== null && <PersonAvatar handle={person} />}
      </div>
    </section>
  );
}

const Bubble = ({ children }: { children: ReactNode }) => (
  <div className="rd-bubble" data-testid="dashboard.reader.message.text">
    {children}
  </div>
);

/** What a person sent in one of Pilot's chats, as the chat draws it (`person-message.tsx`): the quotes an old message opens with over it, its links the record's. */
function PersonWords({ text }: { text: string }) {
  const { lead, rest } = leadQuotes(text);
  return (
    <>
      {lead.map((quote, index) => (
        <QuoteLine key={index} quote={quote} />
      ))}
      {rest !== '' && (
        <Bubble>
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

interface OpenedProps {
  className: string;
  title: string;
  line: ReactNode;
  /** The line reads a conversation, its chevron alone opening what is under it. */
  onRead?: () => void;
  testId: string;
  children: ReactNode;
}

/** One muted line that opens to what is under it: by a press, or as the browser's search finds a hit there. */
function Opened({ className, title, line, onRead, testId, children }: OpenedProps) {
  const [open, setOpen] = useState(false);
  const turn = () => setOpen(!open);
  const chevron = <ChevronRight className="icon" aria-hidden="true" />;
  return (
    <div className={cn(className, open && 'open')} data-testid={testId}>
      {onRead === undefined ? (
        <button type="button" className="rd-row" aria-expanded={open} title={title} onClick={turn}>
          {chevron}
          {typeof line === 'string' ? <span className="given">{line}</span> : line}
        </button>
      ) : (
        <div className="rd-row">
          <button type="button" className="turn" aria-expanded={open} aria-label={title} title={title} onClick={turn}>
            {chevron}
          </button>
          <button type="button" className="reads" title="Read the conversation it started" onClick={onRead} data-testid="dashboard.reader.tool.reads">
            {line}
            <TranscriptSign />
          </button>
        </div>
      )}
      <Found open={open} onFound={() => setOpen(true)}>
        {children}
      </Found>
    </div>
  );
}

/** What stands under a line, out of sight until it is `open`, but for the browser's search, which says so as it goes to a hit in it (`hidden="until-found"`, which React writes no value of). */
function Found({ open, onFound, children }: { open: boolean; onFound: () => void; children: ReactNode }) {
  const box = useRef<HTMLDivElement | null>(null);
  const found = useRef(onFound);
  const ref = useCallback<RefCallback<HTMLDivElement>>((element) => {
    if (element === null) return;
    box.current = element;
    element.setAttribute('hidden', 'until-found');
    const open = () => found.current();
    element.addEventListener('beforematch', open);
    return () => element.removeEventListener('beforematch', open);
  }, []);
  useEffect(() => {
    found.current = onFound;
  });
  useEffect(() => {
    if (open) box.current!.removeAttribute('hidden');
    else box.current!.setAttribute('hidden', 'until-found');
  }, [open]);
  return <div ref={ref}>{children}</div>;
}
