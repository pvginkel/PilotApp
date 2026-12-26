/**
 * The handle step's page (F137): what a handle is and the field that takes it, started with the
 * token's name made to fit one. Its Choose is a press that writes, the spinner at its start once it
 * has waited (F148).
 */

import { useId, useRef, useState, type FormEvent } from 'react';
import { BusyIcon } from '@/components/shared/busy-icon';
import { ScrollBar } from '@/components/shared/scroll-bar';
import { usePress } from '@/hooks/use-press';

interface HandlePageProps {
  /** What the field starts with. */
  prefill: string;
  /** A handle is being written, or is chosen, the app not open yet. */
  choosing: boolean;
  /** Writes the handle; its promise answers whether or not the handle was refused. */
  onChoose: (handle: string) => Promise<void>;
}

export function HandlePage({ prefill, choosing, onChoose }: HandlePageProps) {
  const [handle, setHandle] = useState(prefill);
  const page = useRef<HTMLElement>(null);
  const press = usePress();
  const busy = press.held !== null || choosing;
  const formId = useId();

  const submit = (event: FormEvent) => {
    event.preventDefault();
    press.run(() => onChoose(handle));
  };

  return (
    <div className="scroll-frame">
      <main ref={page} className="people-page scroll-view" data-testid="people.handle-step">
        <section>
          <h1>Choose your handle</h1>
          <p>The short name that stands for you in Pilot&rsquo;s files.</p>
          <p id={formId}>Lower-case letters, digits and hyphens. Once chosen, it cannot be changed.</p>
          {/* Enter in the field submits the form: a handle holds no line break. */}
          <form className="field-row" onSubmit={submit}>
            <input
              className="field"
              aria-label="Handle"
              aria-describedby={formId}
              value={handle}
              onChange={(event) => setHandle(event.target.value)}
              autoFocus
              autoComplete="off"
              autoCapitalize="none"
              spellCheck={false}
              data-testid="people.handle-step.field"
            />
            <button
              type="submit"
              className="btn btn-primary"
              disabled={handle === '' || busy}
              data-testid="people.handle-step.choose"
            >
              <BusyIcon busy={busy} />
              Choose
            </button>
          </form>
        </section>
      </main>
      <ScrollBar view={page} testId="people.handle-step.scrollbar" />
    </div>
  );
}
