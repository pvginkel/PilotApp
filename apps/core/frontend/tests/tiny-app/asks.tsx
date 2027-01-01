/**
 * What the tiny app has of the shell's page and what it puts there: who is signed in, the theme and the size, its title,
 * the navigation and the bar of a phone's home, a dialog under which the shell's page is dimmed, its toasts, a call that
 * waits for the shell to renew the sign-in, and presses that write, one at a time with those of all the other pages. It
 * says what it is saving, by a press or by none.
 */

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react';
import type { Frame } from 'pilot-core-frame';
import { Dialog, usePress } from 'pilot-ui';
import { wantsAt } from './wants';

/** How the page stands: its theme and its zoom. */
const look = () => `${document.documentElement.dataset.theme} at ${document.documentElement.style.getPropertyValue('--zoom')}`;

function CastOff({ frame: { dialogOpen }, onClose }: { frame: Pick<Frame, 'dialogOpen'>; onClose: () => void }) {
  useEffect(() => dialogOpen(onClose), [dialogOpen, onClose]);
  return (
    <Dialog title="Cast off?" onClose={onClose} testId="tiny.dialog">
      <div className="dialog-actions">
        <button type="button" className="btn" onClick={onClose}>
          Stay
        </button>
        <button type="button" className="btn btn-primary" onClick={onClose}>
          Cast off
        </button>
      </div>
    </Dialog>
  );
}

/** Signs the harbour's book, whose answer it shows. */
function Book({ frame: { send, timed } }: { frame: Pick<Frame, 'send' | 'timed'> }) {
  const [answers, setAnswers] = useState<string[]>([]);
  const sign = async (words: string) => {
    const init = { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ words }) };
    const answer = await timed(send(new Request('/api/harbour/ui/book', init)));
    const { signed } = (await answer.json()) as { signed?: string };
    setAnswers((answers) => [...answers, `${answer.status} ${signed ?? ''}`.trim()].sort());
  };
  const signAll = () => ['Ada', 'Ben', 'Cleo'].forEach((words) => void sign(words));
  return (
    <>
      <button type="button" onClick={() => void sign('Ada')}>
        Sign the book
      </button>
      <button type="button" onClick={signAll}>
        Sign it, all three
      </button>
      <p data-testid="tiny.book">{answers.join(', ')}</p>
    </>
  );
}

/** Loads crates, each a write that is under way until the crane sets it down, and counts them. */
function Crane({ frame: { saving } }: { frame: Pick<Frame, 'saving'> }) {
  const press = usePress();
  const [crates, setCrates] = useState(0);
  const setDown = useRef(() => {});
  const lift = () => {
    setCrates((crates) => crates + 1);
    saving(true);
    return new Promise<void>((resolve) => {
      setDown.current = () => {
        saving(false);
        resolve();
      };
    });
  };
  return (
    <>
      <button type="button" onClick={() => press.run(lift)}>
        Lift a crate
      </button>
      <button type="button" onClick={() => void lift()}>
        Let the crane lift one
      </button>
      <button type="button" onClick={() => setDown.current()}>
        Set it down
      </button>
      <p data-testid="tiny.crates">Crates: {crates}</p>
    </>
  );
}

export function Asks({ name, pathname, frame }: { name: string; pathname: string; frame: Frame }) {
  const { person, want, toast, dropToast } = frame;
  const self = useSyncExternalStore(person.onChange, person.read);
  const [first] = useState(look);
  const [asking, setAsking] = useState(false);
  const close = useCallback(() => setAsking(false), []);
  const [copies, setCopies] = useState(0);
  useEffect(() => want(wantsAt(name, pathname)), [want, name, pathname]);
  const copy = () => {
    setCopies(copies + 1);
    toast({ name: 'copied', kind: 'success', words: `Copied from the ${name}, ${copies + 1}` });
  };
  return (
    <section>
      <p data-testid="tiny.person">
        {self.name}, @{self.handle}, {self.initials} in {self.avatar_slot}
      </p>
      <p data-testid="tiny.look">{first} at first</p>
      <button type="button" onClick={() => setAsking(true)}>
        Cast off
      </button>
      <button type="button" onClick={copy}>
        Copy
      </button>
      <button type="button" onClick={() => dropToast('copied')}>
        Take the copy back
      </button>
      <button type="button" onClick={() => toast({ kind: 'error', words: 'The crane is stuck', detail: 'Crane 4 of 6: no power', lasts: 3000 })}>
        Lift
      </button>
      <Book frame={frame} />
      <Crane frame={frame} />
      {asking && <CastOff frame={frame} onClose={close} />}
    </section>
  );
}
