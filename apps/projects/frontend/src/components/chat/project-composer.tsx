/**
 * The Chat tab's composer, the shared one (composer.tsx) with the project chat's own over it. Pilot
 * answers in it, and Stop shows in every member's composer whoever sent the message. Its foot names
 * the model and effort a message runs on, the open chat's, else the brain's, which the chat a
 * message opens takes; it holds no menu (F44.3). A message with no chat open starts one, which the
 * tab shows where it opens. Its words are kept by the project,
 * under `chat/<project id>` (use-discuss.ts), the chips Discuss put at the field's start among them
 * as their links (F39.3); Discuss puts the focus in the field, at its end, once nothing lies over
 * it. In an archived project it takes no message, and says why (F128.5); the server refuses one all
 * the same. In a draft it lies over the definition chat, in the timeline's column (F46.1), and so
 * does a new project's, whose box its first send wires (`new-project.tsx`), its field waiting from
 * that send until the draft shows.
 */

import { useEffect, useRef, type ComponentProps } from 'react';
import { useSendMessage, useStopChat } from '@/hooks/use-chats';
import { composerField, focusTaken, useDiscussFocus } from '@/hooks/use-discuss';
import { useArchived } from '@/hooks/use-projects';
import type { RunsOn } from '@/lib/chat/runs-on';
import type { ChatHome } from './chat-empty-state';
import { focusAtEnd } from './chat-field';
import { Composer } from './composer';
import { PILOT } from './party';

export interface ProjectComposerProps {
  projectId: string;
  /** Where the chat it sends to stands. */
  home: ChatHome;
  /** What a message to the project's chat runs on; undefined until read. */
  runsOn: RunsOn | undefined;
  /** Whether Pilot answers in the project's chat. */
  answering: boolean;
  /** A message of this browser's left for the server. */
  onSent: () => void;
  /** Discuss put the focus in the field. */
  onDiscussed: () => void;
  /** It lies under a tab or the overlay: it takes no focus. */
  covered: boolean;
}

export function ProjectComposer(props: ProjectComposerProps) {
  const { projectId } = props;
  const sending = useSendMessage(projectId);
  const stopping = useStopChat(projectId);
  const archived = useArchived(projectId);
  return <ProjectComposerView {...props} send={sending.act} stop={stopping} archived={archived} />;
}

interface ProjectComposerViewProps extends ProjectComposerProps {
  /** Writes a message to the project's chat: whether the server took it. */
  send: ComponentProps<typeof Composer>['send'];
  /** Writes the Stop of Pilot's answer, and whether one is on its way. */
  stop: ComponentProps<typeof Composer>['stop'];
  /** The project is archived: it takes no message. */
  archived: boolean;
}

/** The composer as it stands, on the writes and the project's standing it is given. */
export function ProjectComposerView({
  projectId,
  home,
  runsOn,
  answering,
  onSent,
  onDiscussed,
  covered,
  send,
  stop,
  archived,
}: ProjectComposerViewProps) {
  const focus = useDiscussFocus(projectId);
  const field = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!focus || covered) return;
    focusTaken(projectId);
    focusAtEnd(field.current!);
    onDiscussed();
  }, [focus, covered, projectId, onDiscussed]);

  return (
    <Composer
      chatKey={composerField(projectId)}
      home={home}
      party={PILOT}
      runsOn={runsOn}
      answering={answering}
      send={send}
      stop={stop}
      onSent={onSent}
      field={field}
      enter="project"
      disabled={archived}
    >
      {archived && (
        <p className="mb-2 text-sm/[1.6] text-muted-foreground" data-testid="chat.composer.archived">
          The project is archived: bring it back to message Pilot.
        </p>
      )}
    </Composer>
  );
}
