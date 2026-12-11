/**
 * The Environments popup (F177): KubeCoder's VS Code environment list in Pilot, for upkeep alone,
 * in parity with it (D300). In the session log's frame (`pop-sheet.tsx`, F177.1), over the screen
 * that opens it: on the side's tint, 90 % of the screen's width up to 640 px, up to 560 px tall,
 * centred both ways; its cross, Esc, a press outside it and a press on what opened it closing it,
 * and its opener closing it as the screen goes out of sight or the window crosses a phone's width.
 * It opens on the default list every time.
 *
 * Its head (F177.2): "Environments" and the list's dimmed description (`env-list.ts`); then the
 * eye, "Show hidden environments", or on the hidden list the arrow, "Back", one button that keeps
 * the focus as it swaps; ?, "Open Help", KubeCoder's manual in a new tab; the cross. Under it one of
 * the two lists (F177.3), live (`use-fleet.ts`, F177.12), in KubeCoder's order: an empty default
 * list KubeCoder's "No environments are running.", with the link to the hidden list where that holds
 * any; an empty hidden list nothing; neither before Pilot has read the fleet once.
 *
 * A row (F177.4): one line, 28 px, the state's icon (`env-icons.tsx`), the name, or the id in mono,
 * and at its end a managed one's "M", "Managed by <client>" its tooltip, a row with none keeping no
 * room for it, then its buttons (`env-acts.tsx`, F177.6), shown while the row is under the pointer,
 * one of them has the keyboard's focus or a question stands on one, and always on a touch screen;
 * hidden, they take no room, so that the "M" stands at the row's end. No row is selected: a row
 * never takes the focus, a click on it does nothing, and it is tinted under the pointer. Its
 * tooltip is KubeCoder's hover (`env-row.ts`, F177.5). A Start or a Retry waiting on KubeCoder's
 * answer turns the row's icon to the loader (`use-env-starts.ts`); a Start of one of yours on the
 * hidden list takes the view back to the default list once KubeCoder accepts it, a managed one's
 * leaving it there.
 *
 * On a phone it is a screen of its own over the home's tabs (F98.4): the whole screen with no edge,
 * shadow or cross, its head a view's, the arrow back at its left closing it, as Esc does; its opener
 * keeps it in the browser's history, which Back takes off. A row there is 40 px, has no tooltip and
 * shows its buttons always.
 */

import { useLayoutEffect, useRef, useState } from 'react';
import { ArrowLeft, CircleHelp, Eye } from 'lucide-react';
import { RowActs } from '@/components/environments/env-acts';
import { EnvStateIcon } from '@/components/environments/env-icons';
import { PopSheet } from '@/components/shared/pop-sheet';
import { useEnvStarts, type StartVerb } from '@/hooks/use-env-starts';
import { useFleet } from '@/hooks/use-fleet';
import { usePhone } from '@/hooks/use-phone';
import { environmentList } from '@/lib/env-list';
import { environmentTooltip } from '@/lib/env-row';
import { labelOf, named, type FleetEnvironment } from '@/lib/fleet';
import { useEscape } from '@/lib/keys';
import { cn } from '@/lib/utils';
import './environments.css';

/** KubeCoder's manual. */
const HELP = 'https://kubecoder.home/help/';

interface EnvPopupProps {
  /** Its cross, Esc and a press outside it; on a phone its arrow back and Esc. */
  onClose: () => void;
  /** What opened it, pressed again: its click closes it. */
  opener: (target: Element) => boolean;
  testId: string;
}

export function EnvPopup({ onClose, opener, testId }: EnvPopupProps) {
  const phone = usePhone();
  const fleet = useFleet();
  const starts = useEnvStarts();
  const [hiddenShown, setHiddenShown] = useState(false);
  const body = useRef<HTMLDivElement>(null);
  // The list shown, for a start that lands later, false once the popup has gone.
  const onHidden = useRef(false);
  useLayoutEffect(() => {
    onHidden.current = hiddenShown;
    return () => {
      onHidden.current = false;
    };
  }, [hiddenShown]);
  const { rows, description, anyHidden } = environmentList(fleet?.environments ?? [], hiddenShown);
  useEscape('overlay', phone, onClose);

  const swap = (toHidden: boolean) => {
    setHiddenShown(toHidden);
    body.current!.scrollTop = 0;
  };
  // KubeCoder's `startLeavesHiddenList()`: a start moves one of yours off the hidden list.
  const start = (environment: FleetEnvironment, verb: StartVerb) =>
    starts.start(environment, verb, () => {
      if (onHidden.current && environment.managed_by === null) swap(false);
    });

  return (
    <PopSheet
      className={cn('envpop', phone && 'phone')}
      back={
        phone && (
          <button
            type="button"
            className="btn btn-ghost btn-icon ek-exit"
            onClick={onClose}
            title="Close"
            aria-label="Close"
            data-testid={`${testId}.exit`}
          >
            <ArrowLeft className="icon" aria-hidden="true" />
          </button>
        )
      }
      titles={
        <>
          <h2 data-testid={`${testId}.title`}>Environments</h2>
          {description !== null && (
            <span className="ek-desc" data-testid={`${testId}.description`}>
              {description}
            </span>
          )}
        </>
      }
      acts={
        <>
          <button
            type="button"
            className="btn btn-ghost btn-sm btn-icon"
            onClick={() => swap(!hiddenShown)}
            title={hiddenShown ? 'Back' : 'Show hidden environments'}
            aria-label={hiddenShown ? 'Back' : 'Show hidden environments'}
            data-testid={`${testId}.swap`}
          >
            {hiddenShown ? <ArrowLeft className="icon" aria-hidden="true" /> : <Eye className="icon" aria-hidden="true" />}
          </button>
          <a
            className="btn btn-ghost btn-sm btn-icon"
            href={HELP}
            target="_blank"
            rel="noreferrer"
            title="Open Help"
            aria-label="Open Help"
            data-testid={`${testId}.help`}
          >
            <CircleHelp className="icon" aria-hidden="true" />
          </a>
        </>
      }
      onClose={phone ? undefined : onClose}
      opener={opener}
      testId={testId}
    >
      <div ref={body} className="ek-body" data-testid={`${testId}.body`}>
        {rows.length > 0 ? (
          <div role="list" aria-label="Environments" data-testid={`${testId}.list`}>
            {rows.map((environment) => (
              <Row
                key={environment.env_id}
                environment={environment}
                tooltip={!phone}
                starting={starts.starting(environment.env_id)}
                onStart={start}
                testId={testId}
              />
            ))}
          </div>
        ) : (
          fleet?.read === true &&
          !hiddenShown && (
            <div className="ek-empty" data-testid={`${testId}.empty`}>
              <p>No environments are running.</p>
              {anyHidden && (
                <button type="button" className="ek-link" onClick={() => swap(true)} data-testid={`${testId}.empty.link`}>
                  Show stopped and managed environments
                </button>
              )}
            </div>
          )
        )}
      </div>
    </PopSheet>
  );
}

interface RowProps {
  environment: FleetEnvironment;
  tooltip: boolean;
  starting: boolean;
  onStart: (environment: FleetEnvironment, verb: StartVerb) => void;
  testId: string;
}

function Row({ environment, tooltip, starting, onStart, testId }: RowProps) {
  return (
    <div
      className="ek-row"
      role="listitem"
      title={tooltip ? environmentTooltip(environment) : undefined}
      data-env-id={environment.env_id}
      data-testid={`${testId}.env`}
    >
      <EnvStateIcon environment={environment} starting={starting} />
      <span className={cn('ek-name', !named(environment) && 'mono')} data-testid={`${testId}.env.name`}>
        {labelOf(environment)}
      </span>
      <span className="ek-end">
        {environment.managed_by !== null && (
          <span className="ek-badge" title={`Managed by ${environment.managed_by}`} data-testid={`${testId}.env.badge`}>
            M
          </span>
        )}
        <RowActs environment={environment} starting={starting} onStart={onStart} testId={`${testId}.env`} />
      </span>
    </div>
  );
}
