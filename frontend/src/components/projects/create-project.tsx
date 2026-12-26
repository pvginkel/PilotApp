/**
 * Create project (F48; D119), at the end of a draft's definition chat, scrolling with it, once the
 * head's `create_refusal` is null: Pilot's turn over and a draft with a valid slug written. While
 * the head gives a reason there is no button at all, and it is never shown disabled. The ready box
 * (ready-box.tsx) holds the button and a muted line saying the project is ready to be created.
 * It asks first, in the app's one question under it (F67.1; ask.tsx), its act *Create project* in
 * the primary, with the button's tooltip for its own. The act makes the `opened` transition, by the
 * person, a press that writes (F148); a refusal the head cannot give, no controller or no store
 * environment, comes back as the request's error. It places the setup, Pilot's work, so the act's
 * icon is the job's mark under the mouse, the button, which only asks, keeping its own (F59.3).
 */

import { Plus } from 'lucide-react';
import { AskPop } from '@/components/shared/ask';
import { ReadyBox } from '@/components/shared/ready-box';
import { useAsk } from '@/hooks/use-ask';
import { told } from '@/hooks/use-item-writes';
import { usePress } from '@/hooks/use-press';
import type { ProjectHead as Project } from '@/hooks/use-projects';
import { usePostProjectsTransitionsByProjectId } from '@/lib/api/generated/hooks';
import { UNTIL_READ } from '@/lib/api/until-read';
import { trackFormError, trackFormSubmit, trackFormSuccess } from '@/lib/test/form-instrumentation';
import { cn } from '@/lib/utils';

const CREATE_FORM = 'project.create';
const WORDS = 'Hand the project to Pilot: it sets it up and starts the plan';

export function CreateProject({ project }: { project: Project }) {
  // Answers once every query is read again, the head included, and the screens show it: until then
  // a second press would ask for the same change.
  const { mutateAsync: create } = usePostProjectsTransitionsByProjectId(UNTIL_READ);
  const onCreate = () => create({ path: { project_id: project.id }, body: { kind: 'opened' } }).finally(told);
  return <CreateReady refusal={project.create_refusal} onCreate={onCreate} />;
}

interface CreateReadyProps {
  /** Why the project cannot be created yet, the head's `create_refusal`: there is no box while it says. */
  refusal: Project['create_refusal'];
  /** Writes the transition, and answers once the screens show it, or is refused, which the query client has toasted by then. */
  onCreate: () => Promise<unknown>;
}

/** The box, its button and the question under it. */
export function CreateReady({ refusal, onCreate }: CreateReadyProps) {
  const press = usePress();
  const ask = useAsk();
  const { anchor } = ask;
  if (refusal !== null) return null;
  const pending = press.held !== null;
  const act = () => {
    press.run(() => {
      trackFormSubmit(CREATE_FORM);
      // By the write's own promise, which answers here though the head read open has unmounted the
      // definition chat, and the box with it.
      return onCreate().then(
        () => trackFormSuccess(CREATE_FORM),
        () => trackFormError(CREATE_FORM),
      );
    });
  };
  return (
    <ReadyBox testId="project.create-ready">
      <button
        ref={anchor}
        type="button"
        className={cn('btn btn-primary btn-sm', ask.open && 'asking')}
        title={WORDS}
        {...ask.trigger}
        data-testid="project.create"
      >
        <Plus className="icon" aria-hidden="true" />
        Create project
      </button>
      <span data-testid="project.create-ready.line">The project is ready to be created.</span>
      <AskPop ask={ask} label="Create project" icon={Plus} tone="primary" title={WORDS} starts pending={pending} onAct={act} testId="project.create-ask" />
    </ReadyBox>
  );
}
