/** The keys list (F110), which `?` opens: Pilot's own keys. */

import { Dialog } from 'pilot-ui';
import { APP_LAYERS } from '@/lib/keys';

export function KeysList({ onClose }: { onClose: () => void }) {
  return (
    <Dialog layer={APP_LAYERS.keys} title="Keys" onClose={onClose} testId="shell.keys">
      <dl className="keys">
        <dt>
          <kbd>Ctrl</kbd>+<kbd>Enter</kbd>
        </dt>
        <dd>send, in a text field; Cmd+Enter on a Mac</dd>
        <dt>
          <kbd>Esc</kbd>
        </dt>
        <dd>close what is on top, one per press</dd>
        <dt>
          <kbd>?</kbd>
        </dt>
        <dd>this list</dd>
      </dl>
    </Dialog>
  );
}
