/**
 * Create in the Environments popup (F177.10), KubeCoder's (its `extension.ts`, `pickRepo()` and
 * `runCreateEnvironment()`), in the list's place while the head's + is pressed: "Create an
 * environment" with the arrow back, and the find field, "Pick a recent repository, or type to
 * search", focused as it opens. Under it the repositories (`use-repo-search.ts`): with nothing
 * typed KubeCoder's recent ones, the latest first; typed, its search's, the best first; where it
 * has none "No repository has been used yet — type to search." or "No repository matches
 * “<text>”.", and a read that fails "Repositories could not be read — <cause>". ↓ and ↑ move the
 * highlight over them, round their ends, the first highlighted as an answer lands and as a key is
 * typed; Enter presses the one highlighted; Esc and the arrow go back to the list, as the + pressed
 * again does.
 *
 * A press on a repository ends the search, as KubeCoder hides its picker on accept, so that no
 * answer landing later replaces the rows under the question; it asks "Create an environment for
 * <repo>?" in the app's one question, its head alone, Create its act in the primary, no name asked. The act is a press that writes (F148),
 * POST /api/projects/ui/environments, an environment no client manages: created, the popup goes back to the
 * default list, where the new environment arrives as KubeCoder reports it; refused, a toast, "The
 * environment was not created — <cause>", and the question stands. Its form event is
 * `envs.create`'s, its field `repo`. `Create` reads and writes, and `CreateView` draws what it is
 * handed.
 */

import { useLayoutEffect, useRef, useState, type KeyboardEvent } from 'react';
import { ArrowLeft, Plus } from 'lucide-react';
import { AskPop } from '@/components/shared/ask';
import { FindField } from '@/components/shared/find-field';
import { useAsk } from '@/hooks/use-ask';
import { causeOf, type Refusal } from '@/hooks/use-env-acts';
import { usePress } from '@/hooks/use-press';
import { useRepoSearch, type RepoListing } from '@/hooks/use-repo-search';
import { useToast } from '@/hooks/use-toast';
import { usePostEnvironments } from '@/lib/api/generated/hooks';
import { trackFormError, trackFormSubmit, trackFormSuccess } from '@/lib/test/form-instrumentation';
import { cn } from '@/lib/utils';

const FORM = 'envs.create';

/** The key of a Create's press, before its repository. */
const CREATE = 'create:';

export interface CreateProps {
  /** Back to the list: Esc and the arrow. */
  onBack: () => void;
  /** Created: the new environment's id. */
  onCreated: (envId: string) => void;
  /** The popup's: the view's is `<testId>.create`. */
  testId: string;
}

export function Create({ onBack, onCreated, testId }: CreateProps) {
  const { listing, query, end } = useRepoSearch();
  const { mutateAsync } = usePostEnvironments();
  const create = async (repo: string): Promise<Refusal | null> => {
    const fields = { repo };
    trackFormSubmit(FORM, fields);
    // A request that fails is the global handler's toast.
    const answer = await mutateAsync({ body: { repo } }).catch(() => null);
    if (answer === null || answer.env_id === null) {
      trackFormError(FORM, fields);
      return answer;
    }
    trackFormSuccess(FORM, fields);
    onCreated(answer.env_id);
    return null;
  };
  return <CreateView listing={listing} onQuery={query} onAsk={end} onCreate={create} onBack={onBack} testId={testId} />;
}

interface CreateViewProps {
  /** The last answer; null until the first lands. */
  listing: RepoListing | null;
  /** A key typed: the text as it stands now. */
  onQuery: (text: string) => void;
  /** A repository's question opens. */
  onAsk: () => void;
  /** Creates an environment of the repository: the controller's refusal, or null where there is none to say. */
  onCreate: (repo: string) => Promise<Refusal | null>;
  /** Back to the list: Esc and the arrow. */
  onBack: () => void;
  /** The popup's: the view's is `<testId>.create`. */
  testId: string;
}

export function CreateView({ listing, onQuery, onAsk, onCreate, onBack, testId }: CreateViewProps) {
  const [text, setText] = useState('');
  // The highlight, with the answer it was moved over: each answer highlights its first.
  const [chosen, setChosen] = useState<{ of: RepoListing | null; at: number }>({ of: null, at: 0 });
  const field = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLDivElement>(null);
  // The highlight moved by a key, which scrolls it into view.
  const moved = useRef(false);
  const press = usePress();
  const { showError } = useToast();
  const repositories = listing?.repositories ?? [];
  const highlight = chosen.of === listing ? chosen.at : 0;
  const id = `${testId}.create`;

  useLayoutEffect(() => {
    field.current!.focus({ preventScroll: true });
  }, []);
  useLayoutEffect(() => {
    if (!moved.current) return;
    moved.current = false;
    list.current!.querySelector('.ek-repo.hl')?.scrollIntoView({ block: 'nearest' });
  }, [highlight]);

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      if (repositories.length === 0) return;
      moved.current = true;
      const step = event.key === 'ArrowDown' ? 1 : -1;
      setChosen({ of: listing, at: (highlight + step + repositories.length) % repositories.length });
    } else if (event.key === 'Enter') {
      // Kept from the question that opens, whose Cancel takes the focus in this press.
      event.preventDefault();
      list.current!.querySelector<HTMLButtonElement>('.ek-repo.hl')?.click();
    } else if (event.key === 'Escape') {
      event.preventDefault();
      onBack();
    }
  };

  const write = (repo: string) => {
    press.run(async () => {
      const refusal = await onCreate(repo);
      if (refusal !== null) showError(`The environment was not created — ${causeOf(refusal)}`);
    }, `${CREATE}${repo}`);
  };

  return (
    <div className="ek-create" data-testid={id}>
      <div className="ek-create-head">
        <button
          type="button"
          className="btn btn-ghost btn-icon"
          onClick={onBack}
          title="Back to the environments"
          aria-label="Back to the environments"
          data-testid={`${id}.back`}
        >
          <ArrowLeft className="icon" aria-hidden="true" />
        </button>
        <span>Create an environment</span>
      </div>
      <FindField
        ref={field}
        value={text}
        onChange={(typed) => {
          setText(typed);
          setChosen({ of: listing, at: 0 });
          onQuery(typed);
        }}
        placeholder="Pick a recent repository, or type to search"
        label="Create an environment"
        onKeyDown={onKeyDown}
        testId={`${id}.find`}
      />
      <div ref={list} className="ek-repos" role="listbox" aria-label="Repositories" data-testid={`${id}.list`}>
        {listing !== null && listing.repositories === null && (
          <div className="ek-notice" data-testid={`${id}.failed`}>
            Repositories could not be read — {causeOf(listing)}
          </div>
        )}
        {listing !== null && listing.repositories?.length === 0 && (
          <div className="ek-notice" data-testid={`${id}.none`}>
            {listing.query === '' ? 'No repository has been used yet — type to search.' : `No repository matches “${listing.query}”.`}
          </div>
        )}
        {repositories.map((repo, at) => (
          <Repo
            key={repo}
            repo={repo}
            highlighted={at === highlight}
            pending={press.held === `${CREATE}${repo}`}
            onAsk={onAsk}
            onCreate={write}
            testId={`${id}.repo`}
          />
        ))}
      </div>
    </div>
  );
}

interface RepoProps {
  repo: string;
  highlighted: boolean;
  /** Its Create's press waits. */
  pending: boolean;
  /** Its question opens. */
  onAsk: () => void;
  onCreate: (repo: string) => void;
  /** Its own: its question's is `<testId>.ask`. */
  testId: string;
}

/** A repository, whose press asks whether to create an environment of it. */
function Repo({ repo, highlighted, pending, onAsk, onCreate, testId }: RepoProps) {
  const ask = useAsk();
  const { anchor } = ask;
  return (
    <>
      <button
        ref={anchor}
        type="button"
        className={cn('ek-repo', highlighted && 'hl', ask.open && 'asking')}
        role="option"
        aria-selected={highlighted}
        tabIndex={-1}
        {...ask.trigger}
        onClick={() => {
          if (!ask.open) onAsk();
          ask.trigger.onClick();
        }}
        data-repo={repo}
        data-testid={testId}
      >
        {repo}
      </button>
      <AskPop
        ask={ask}
        label="Create"
        icon={Plus}
        tone="primary"
        title={`Create an environment for ${repo}`}
        head={`Create an environment for ${repo}?`}
        pending={pending}
        onAct={() => onCreate(repo)}
        testId={`${testId}.ask`}
      />
    </>
  );
}
