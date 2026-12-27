/**
 * The environment picker in its two forms, on environments the test builds: `PagePicker`, the page
 * form in a new chat's column, and `ModalPicker`, the modal over its screen with what opens it, on a
 * phone's window a view of its own; and `pickerIn()`, either by its parts. It is New chat's, or with
 * a `repo` the one of a chat whose environment is gone. A pick and a read of an environment's folders
 * are the test's own calls, and one it does not give is told with a `console.error`, which fails the
 * test.
 */

import { useRef, useState } from 'react';
import type { Locator } from 'vitest/browser';
import { ChatColumn } from '@/components/chat/chat-column';
import { NOWHERE } from '@/components/chat/composer';
import { EnvPickerSheet, type EnvPick, type Pick as Picked } from '@/components/environments/env-picker';
import type { FoldersRead } from '@/hooks/use-folder-pick';
import type { FleetEnvironment } from '@/lib/fleet';
import { Box } from '@/testing/chat';
import { ShellKeys } from '@/testing/shell-keys';
import '@/components/chats/chats.css';

const noPick = () => console.error('The test gave no `onPick`');
const noRead = (): Promise<never> => {
  console.error('The test gave no `readFolders`');
  return Promise.reject(new Error('readFolders'));
};

/** New chat's picker, or the one of the chat of `repo` whose environment is gone. */
type Whose = { repo?: undefined; onPick?: (pick: Picked) => void } | { repo: string; onPick?: (pick: EnvPick) => void };

type Given = Whose & {
  /** The fleet's environments, none unless given. */
  environments?: FleetEnvironment[];
  /** The read of a picked environment's folders. */
  readFolders?: (env: FleetEnvironment) => Promise<FoldersRead>;
  testId?: string;
};

const then = <T,>(close: () => void, onPick: (pick: T) => void = noPick) => (pick: T) => {
  close();
  onPick(pick);
};
/** The switches the picker opens with, a pick closing it first where it closes. */
const switchesOf = (whose: Whose, close: () => void = () => undefined) =>
  whose.repo === undefined
    ? { pilot: true as const, folders: true as const, onPick: then(close, whose.onPick) }
    : { pilot: false as const, folders: false as const, repo: whose.repo, onPick: then(close, whose.onPick) };

/** The page form, in the column of a new chat with nothing picked, over its composer. */
export const PagePicker = ({ environments = [], readFolders = noRead, testId = 'picker', ...whose }: Given) => (
  <div className="chats h-window flex flex-col">
    <ShellKeys />
    <ChatColumn home="feed" covered={false} composer={<Box home="feed" off={NOWHERE} />} testId="chats.chat">
      <div className="cn">
        <EnvPickerSheet form="page" {...switchesOf(whose)} fleet={{ read: true, environments }} readFolders={readFolders} testId={testId} />
      </div>
    </ChatColumn>
  </div>
);

/** The modal over its screen, closed until its `opener` is pressed; a pick closes it, as its cross does. */
export function ModalPicker({ environments = [], readFolders = noRead, testId = 'picker', ...whose }: Given) {
  const [open, setOpen] = useState(false);
  const opener = useRef<HTMLButtonElement>(null);
  const close = () => setOpen(false);
  return (
    <div className="relative h-window">
      <ShellKeys />
      <button ref={opener} type="button" onClick={() => setOpen(true)} data-testid="opener">
        Open the picker
      </button>
      {open && (
        <EnvPickerSheet
          form="modal"
          {...switchesOf(whose, close)}
          fleet={{ read: true, environments }}
          readFolders={readFolders}
          onClose={close}
          opener={(target) => opener.current!.contains(target)}
          testId={testId}
        />
      )}
    </div>
  );
}

/** The picker of `testId` in `screen`, by its parts. */
export function pickerIn(screen: Pick<Locator, 'getByTestId' | 'css'>, testId = 'picker') {
  const root = screen.getByTestId(testId);
  const part = (name: string) => root.getByTestId(`${testId}.${name}`);
  const rows = part('env');
  const at = (name: string, attribute: string, value: string) => root.css(`[data-testid="${testId}.${name}"][${attribute}="${value}"]`);
  return {
    root,
    title: part('title'),
    /** Its head's arrow back, and its cross. */
    back: part('back'),
    close: part('close'),
    find: part('find'),
    list: part('list'),
    /** The list's first row, whichever it is. */
    first: part('list').css('.ep-row').first(),
    pilot: part('pilot'),
    /** The environments' rows, in the list's order. */
    rows,
    ids: () => rows.elements().map((row) => row.getAttribute('data-env-id')),
    env: (id: string) => at('env', 'data-env-id', id),
    /** The row that swaps yours for the managed ones, its count, and the managed ones' heading in a search. */
    managed: part('managed'),
    count: part('managed.count'),
    managedHead: part('managed-head'),
    /** The line where no environment shows. */
    none: part('none'),
    /** The row the keys highlight where it shows, the list's or the folder screen's over it. */
    highlighted: root.css('.ep-row.hl:visible'),
    /** The folder screen, its list, its skeleton rows, its folders and its failure's line. */
    folders: part('folders'),
    folderList: part('folders.list'),
    skeleton: part('folders.skeleton'),
    folderRows: part('folder'),
    folder: (path: string) => at('folder', 'data-folder', path),
    failed: part('folders.failed'),
  };
}
