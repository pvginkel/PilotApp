/**
 * A draft's Draft tab (F46.3): its `project.md` as Pilot writes it, read again on each of its
 * project's live events (F80.2): its title, then its prose and its asks in their order, each ask
 * answered in place (F47.4), then Pilot's dots while a turn saves it (F35), or, once none does, what
 * Create project does with it. Before its first save it reads "Empty" and what it is for (the
 * mockup's `renderDraft`). A link in it to a document Pilot attached opens that at its address;
 * nothing else in it links (F47.3). An ask an effect line or a quote goes to is scrolled to, its
 * section's heading at the top where it has a section of its own, else its top, and flashed, in a
 * page that is hidden as that is shown (use-draft-place.ts). A read that fails says so (F113).
 */

import { useEffect, useRef, type AnimationEvent } from 'react';
import { Link } from '@tanstack/react-router';
import { goOnceSized, scrollToIn } from '@/components/overlay/scroll-to';
import { Markdown, type DocumentLinkProps } from '@/components/shared/markdown';
import { ProseOfContext } from '@/components/shared/prose-of';
import { DraftBlock } from '@/components/timeline/block';
import { useFlashes } from '@/components/timeline/flash';
import { landingOf, sectionOpenings } from '@/components/timeline/sections';
import { PilotWriting } from '@/components/timeline/writing';
import { useTabReplace } from '@/hooks/use-doc-tabs';
import { useProjectDraft, type ProjectDocument } from '@/hooks/use-document';
import { useDraftPlace } from '@/hooks/use-draft-place';
import { useDraftWrites, type AnswerWrites } from '@/hooks/use-item-writes';
import { useShownProject } from '@/hooks/use-project-address';
import { hungAt, pathOfLink } from '@/hooks/use-timeline';
import { useGetProjectsTimelineByProjectId } from '@/lib/api/generated/hooks';

export function DraftTab({ projectId }: { projectId: string }) {
  const { data, error } = useProjectDraft(projectId, 'panel.draft');
  const writes = useDraftWrites(projectId);
  return <DraftSheet projectId={projectId} data={data} error={error} writes={writes} />;
}

interface DraftSheetProps {
  projectId: string;
  /** The draft as read, and its latest read's failure. */
  data: ProjectDocument | undefined;
  error: Error | null;
  /** The answers of its asks. */
  writes: AnswerWrites;
}

/** The draft as it is drawn, from its read; a link in it reads the timeline for the attachment it names. */
export function DraftSheet({ projectId, data, error, writes }: DraftSheetProps) {
  const { place, reached } = useDraftPlace(projectId);
  const { fresh, flashed, flash } = useFlashes();
  const sheet = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (place === null || data === undefined) return undefined;
    // The panel's body scrolls the tab (panel.tsx).
    const scroller = sheet.current?.closest<HTMLElement>('.scroll-view');
    if (!scroller) {
      reached(place);
      return undefined;
    }
    return goOnceSized(scroller, () => {
      reached(place);
      const drawn = sheet.current;
      const block = drawn?.querySelector<HTMLElement>(`[data-block-id="${CSS.escape(place.block)}"]`);
      // An ask the draft no longer holds is gone to nowhere.
      if (!drawn || !block) return undefined;
      const scroll = () => scrollToIn(scroller, block, 'instant', landingOf(drawn, block));
      scroll();
      flash(place.block);
      return scroll;
    });
  }, [place, data, flash, reached]);

  if (error !== null) {
    return (
      <p className="draft-empty" data-testid="panel.draft.failed">
        The draft did not load.
      </p>
    );
  }
  if (data === undefined) return null;
  if (data.title === null && data.body.length === 0) {
    return (
      <>
        <DraftEmpty />
        {data.writing && <PilotWriting />}
      </>
    );
  }
  const openings = sectionOpenings(data.body);
  return (
    <ProseOfContext.Provider value={data.link}>
      <div ref={sheet} className="draft" data-testid="panel.draft">
        {data.title !== null && (
          <div className="prose">
            <h1 data-testid="panel.draft.title">{data.title}</h1>
          </div>
        )}
        {data.body.map((part, index) =>
          part.type === 'block' ? (
            <DraftBlock
              key={`block ${part.block.id}`}
              projectId={projectId}
              block={part.block}
              title={data.title ?? 'New project'}
              flash={{
                flashing: fresh.has(part.block.id),
                onAnimationEnd: (event: AnimationEvent) => {
                  if (event.target === event.currentTarget) flashed(part.block.id);
                },
              }}
              writes={writes}
            />
          ) : (
            <Markdown key={`prose ${index}`} text={part.markdown} documentLink={DraftLink} section={openings.get(index)} />
          ),
        )}
        {data.writing ? (
          <PilotWriting />
        ) : (
          <p className="draft-foot" data-testid="panel.draft.foot">
            Change anything in the chat. <b>Create project</b> hands it to Pilot, which sets it up and starts the plan.
          </p>
        )}
      </div>
    </ProseOfContext.Provider>
  );
}

/** The draft before its first save, or a new project's before its draft exists. */
export function DraftEmpty() {
  return (
    <p className="draft-empty" data-testid="panel.draft.empty">
      Empty. Pilot writes the project here as you talk, and nothing is set up until you press <b>Create project</b>.
    </p>
  );
}

/** A link of the draft: to an attachment by its path in the project's folder, at its address; any other its words alone. */
function DraftLink({ href, children }: DocumentLinkProps) {
  const { id: projectId, address } = useShownProject();
  const { data } = useGetProjectsTimelineByProjectId({ path: { project_id: projectId } });
  const replace = useTabReplace();
  const hung = data === undefined ? undefined : hungAt(data, pathOfLink(href));
  if (hung === undefined) return <>{children}</>;
  return (
    <Link
      to="/projects/$address/attachments/$"
      params={{ address, _splat: hung.attachment.id }}
      replace={replace}
      data-testid="panel.draft.link"
    >
      {children}
    </Link>
  );
}
