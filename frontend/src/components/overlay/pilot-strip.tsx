/**
 * The strip under an opened document's head while the document is Pilot's (F28.9), gold as the gold
 * bar is: Pilot's mark, what Pilot does on it in a sentence, linking the work item doing it or the
 * run's document awaiting the person's answer, and *Stop and take over* while something of Pilot's
 * on it runs. It asks first, in the app's one question under it (F67.1; ask.tsx), its act *Stop
 * and take over* in the danger's colour, with the button's tooltip for its own. The act stops, by
 * the person, what holds the document, and the document is theirs on the read that follows it,
 * which takes the strip away and the question with it, a press that writes (F148); a refusal is the
 * query client's toast, the API's words, the question standing. While the document awaits its read, a read one waits on
 * another document of its run, or the run holding its blocks waits on the person, there is no Stop.
 */

import { Link } from '@tanstack/react-router';
import { Square } from 'lucide-react';
import { AskPop } from '@/components/shared/ask';
import { Avatar } from '@/components/shared/avatar';
import { useAsk } from '@/hooks/use-ask';
import { useTabReplace } from '@/hooks/use-doc-tabs';
import { useMarkPress } from '@/hooks/use-marks';
import { useShownProject } from '@/hooks/use-project-address';
import { pressed } from '@/hooks/use-reached';
import type { PilotsWork } from '@/hooks/use-timeline';
import { cn } from '@/lib/utils';
import { pilotsStripWords } from '@/lib/utils/status-labels';

const WORDS = 'Stop Pilot’s work on it: the document is yours then';

interface PilotStripProps {
  pilots: PilotsWork;
  /** Whether the document has a text. */
  read: boolean;
  /** Writes the *Stop and take over*, and is refused where the record refuses it. */
  onTakeOver: () => Promise<void>;
}

export function PilotStrip({ pilots, read, onTakeOver }: PilotStripProps) {
  const { before, after } = pilotsStripWords(pilots.doing, read);
  return (
    <div className="pilot-strip" data-testid="overlay.pilot-strip" data-doing={pilots.doing}>
      <Avatar who="pilot" size="xs" />
      <span className="grow" data-testid="overlay.pilot-strip.text">
        {before}
        <Linked pilots={pilots} />
        {after}
      </span>
      {stops(pilots.doing) && <TakeOver onTakeOver={onTakeOver} />}
    </div>
  );
}

/** What the sentence links: the work item doing it, or the run's document awaiting the person's answer. */
function Linked({ pilots }: { pilots: PilotsWork }) {
  const { address } = useShownProject();
  const replace = useTabReplace();
  const { doing, work, asked_in: askedIn } = pilots;
  if (doing === 'waiting_on_answer' && askedIn !== null) {
    return (
      <Link
        to="/projects/$address/documents/$documentId"
        params={{ address, documentId: askedIn.id }}
        replace={replace}
        className="link"
        data-testid="overlay.pilot-strip.link"
      >
        {askedIn.title}
      </Link>
    );
  }
  if ((doing === 'doing' || doing === 'researching') && work !== null) {
    return (
      <Link
        to="/projects/$address/items/$itemId"
        params={{ address, itemId: work.id }}
        replace={replace}
        state={pressed}
        className="link"
        data-testid="overlay.pilot-strip.link"
      >
        {work.title}
      </Link>
    );
  }
  return null;
}

/** Whether the strip offers *Stop and take over*: while something of Pilot's on the document runs. */
function stops(doing: PilotsWork['doing']): boolean {
  switch (doing) {
    case 'pre_ruling':
    case 'asking_writer':
    case 'doing':
    case 'researching':
      return true;
    case 'awaiting_run':
    case 'waiting_on_answer':
      return false;
    default: {
      const unknown: never = doing;
      throw new Error(`Pilot doing ${String(unknown)} has no strip`);
    }
  }
}

function TakeOver({ onTakeOver }: Pick<PilotStripProps, 'onTakeOver'>) {
  // From the act's press until the document is read back as the person's, which takes the strip away.
  const { mark, pending } = useMarkPress(onTakeOver);
  const ask = useAsk();
  const { anchor } = ask;
  return (
    <>
      <button
        ref={anchor}
        type="button"
        className={cn('gold-btn', ask.open && 'asking')}
        {...ask.trigger}
        title={WORDS}
        data-testid="overlay.pilot-strip.stop"
      >
        <Square className="icon" aria-hidden="true" />
        Stop and take over
      </button>
      <AskPop
        ask={ask}
        label="Stop and take over"
        icon={Square}
        tone="danger"
        title={WORDS}
        pending={pending}
        onAct={mark}
        testId="overlay.pilot-strip.stop-ask"
      />
    </>
  );
}
