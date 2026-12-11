/**
 * The Cancel of a registered document a run of Pilot's put to the person, in its foot while the run
 * waits on them with nothing of it in flight and holds a block of another document (F28.9; DB 297
 * to 299): a line saying it is part of Pilot's work on that document, linking it, over a button
 * naming what it takes back. The Cancel closes every open document of the run at once, by the
 * person, and the blocks the run held are theirs again; it has no Undo, so the button asks first, in
 * the app's one question under it, as a work item's Stop does (F67.1, D211; ask.tsx): its act *End
 * that work*, in the danger's colour, whose words, its tooltip, name the documents the Cancel closes
 * and the blocks it gives back. The act is a press that writes, its icon the spinner once it has
 * waited (F148), the question standing until the document reads back as done, which takes the
 * Cancel away and the question with it. A refusal is the query client's toast, the API's words.
 * Its form events are `overlay.cancel`'s.
 */

import { Link } from '@tanstack/react-router';
import { X } from 'lucide-react';
import { AskPop } from '@/components/shared/ask';
import { useAsk } from '@/hooks/use-ask';
import { useTabReplace } from '@/hooks/use-doc-tabs';
import type { ItemDocument } from '@/hooks/use-document';
import { usePress } from '@/hooks/use-press';
import { useShownProject } from '@/hooks/use-project-address';
import { useArchived } from '@/hooks/use-projects';
import { usePostItemsCancelByItemId } from '@/lib/api/generated/hooks';
import { trackFormError, trackFormSubmit, trackFormSuccess } from '@/lib/test/form-instrumentation';
import { cn } from '@/lib/utils';

const FORM = 'overlay.cancel';

type Cancel = NonNullable<ItemDocument['cancel']>;
type TakenBack = Cancel['takes_back'][number];

const AND = new Intl.ListFormat('en', { style: 'long', type: 'conjunction' });

/** The line, the foot's first row, and under it the button. */
export function RunCancel({ itemId, cancel }: { itemId: string; cancel: Cancel }) {
  const { id: projectId } = useShownProject();
  const archived = useArchived(projectId);
  const mutation = usePostItemsCancelByItemId();
  const press = usePress();
  const ask = useAsk();
  const { anchor } = ask;
  // From the act's press until the document is read back as done, which takes the Cancel away.
  const busy = press.held !== null || mutation.isPending || mutation.isSuccess;
  const fields = { item: itemId };
  const run = () => {
    press.run(() => {
      trackFormSubmit(FORM, fields);
      return mutation.mutateAsync({ path: { item_id: itemId } }).then(
        () => trackFormSuccess(FORM, fields),
        () => trackFormError(FORM, fields),
      );
    });
  };
  const names = unique(cancel.takes_back.map((each) => `“${nameOf(each)}”`));
  return (
    <>
      <p className="run-cancel-line" data-testid="overlay.cancel.line">
        Pilot asks this as part of its work on <Documents cancel={cancel} />.
      </p>
      <button
        ref={anchor}
        type="button"
        className={cn('btn run-cancel', ask.open && 'asking')}
        {...ask.trigger}
        disabled={archived}
        title="End that work: this document and every other it put to you close, and what it holds is yours again"
        data-testid="overlay.cancel"
      >
        <X className="icon" aria-hidden="true" />
        Cancel and take back {AND.format(names)}
      </button>
      <AskPop
        ask={ask}
        label="End that work"
        icon={X}
        tone="danger"
        title={actWords(cancel, names)}
        pending={busy}
        onAct={run}
        testId="overlay.cancel-ask"
      />
    </>
  );
}

/** The act's words: the documents the Cancel closes, this one first, and the blocks it gives back, by their names. */
function actWords(cancel: Cancel, names: string[]): string {
  const closed = AND.format(['this document', ...cancel.also_closes.map(({ title }) => `“${title}”`)]);
  const close = cancel.also_closes.length === 0 ? 'closes' : 'close';
  return `End that work: ${closed} ${close} for good, with no Undo, and ${AND.format(names)} ${names.length === 1 ? 'is' : 'are'} yours again`;
}

/** The documents whose blocks it takes back, each linking its address, in their order. */
function Documents({ cancel }: { cancel: Cancel }) {
  const { address } = useShownProject();
  const documents = [...new Map(cancel.takes_back.map(({ document }) => [document.id, document])).values()];
  const replace = useTabReplace();
  return AND.formatToParts(documents.map(({ id }) => id)).map((part, index) => {
    if (part.type === 'literal') return part.value;
    const document = documents.find(({ id }) => id === part.value)!;
    return (
      <Link
        key={index}
        to="/projects/$address/documents/$documentId"
        params={{ address, documentId: document.id }}
        replace={replace}
        className="link"
        data-testid="overlay.cancel.link"
      >
        {document.title}
      </Link>
    );
  });
}

/** What the button calls a block: its own section's heading, else its document's title. */
const nameOf = (block: TakenBack): string => block.heading ?? block.document.title;

const unique = (names: string[]): string[] => [...new Set(names)];
