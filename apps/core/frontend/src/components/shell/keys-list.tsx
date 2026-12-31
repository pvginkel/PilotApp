/** The keys list (F110), which `?` opens: Pilot's own keys, as they are in this browser (enter.ts). */

import { Dialog } from 'pilot-ui';
import { useWhereEnterSends } from '@/exceptions/enter';
import { KEYS_LAYER } from '@/lib/keys';

export function KeysList({ onClose }: { onClose: () => void }) {
  const enterSends = useWhereEnterSends();
  return (
    <Dialog layer={KEYS_LAYER} title="Keys" onClose={onClose} testId="shell.keys">
      <dl className="keys">
        {enterSends !== '' && (
          <>
            <dt>
              <kbd>Enter</kbd>
            </dt>
            <dd>send, {enterSends}, where Ctrl+Enter breaks the line</dd>
          </>
        )}
        <dt>
          <kbd>Ctrl</kbd>+<kbd>Enter</kbd>
        </dt>
        <dd>send, in {enterSends === '' ? 'a' : 'any other'} text field; Cmd+Enter on a Mac</dd>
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
