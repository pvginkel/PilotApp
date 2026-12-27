/**
 * The composer's `…` menu on a new chat (F178.6), the part a use asks for (F184.6), at the foot's
 * left: *Model* (Sonnet, Opus, Fable) and *Effort* (Low, Medium, High, Extra, Max), in the offer's
 * order, a check on the one chosen, the server's default while none is, and "Default" beside the
 * server's default. It opens upward over the chat, flush with the box's left edge, the app's menu
 * (menu.tsx); a pick keeps it open, so that both can be set, and a press outside it or Esc closes
 * it, the focus back in the field. It holds no *Start new chat*: New chat is that.
 */

import type { MouseEvent } from 'react';
import { Check, Ellipsis } from 'lucide-react';
import { Menu } from '@/components/shared/menu';
import { EFFORTS, MODELS, runsOnOf, type Offer, type RunsOnPick } from '@/lib/chat/runs-on';

/** A press on its button leaves the focus in the field, which the menu gives it back to as it closes. */
const keepFocus = (event: MouseEvent) => event.preventDefault();

interface RunsOnMenuProps {
  /** What the server offers; undefined until read. */
  offer: Offer | undefined;
  picked: RunsOnPick;
  onPick: (picked: RunsOnPick) => void;
  /** The box is disabled whole. */
  disabled: boolean;
}

export function RunsOnMenu({ offer, picked, onPick, disabled }: RunsOnMenuProps) {
  const runsOn = runsOnOf(offer, picked);
  return (
    <Menu
      label="The chat’s menu"
      anchorClassName="composer-menu"
      testId="chat.composer.menu"
      trigger={({ open, toggle }) => (
        <button
          type="button"
          className="btn btn-ghost btn-icon composer-btn"
          disabled={disabled || offer === undefined}
          onMouseDown={keepFocus}
          onClick={toggle}
          title="More"
          aria-label="The chat’s menu"
          aria-haspopup="menu"
          aria-expanded={open}
          data-testid="chat.composer.menu.button"
        >
          <Ellipsis className="icon" aria-hidden="true" />
        </button>
      )}
    >
      {offer !== undefined && runsOn !== undefined && (
        <>
          <Choices
            title="Model"
            values={offer.models}
            names={MODELS}
            chosen={runsOn.model}
            fallback={offer.default_model}
            onChoose={(model) => onPick({ ...picked, model })}
            testId="chat.composer.menu.model"
          />
          <Choices
            title="Effort"
            values={offer.reasoning_efforts}
            names={EFFORTS}
            chosen={runsOn.reasoning_effort}
            fallback={offer.default_reasoning_effort}
            onChoose={(reasoning_effort) => onPick({ ...picked, reasoning_effort })}
            testId="chat.composer.menu.effort"
          />
        </>
      )}
    </Menu>
  );
}

interface ChoicesProps<Value extends string> {
  title: string;
  values: readonly Value[];
  names: Readonly<Record<Value, string>>;
  chosen: string;
  /** The server's default. */
  fallback: string;
  onChoose: (value: Value) => void;
  testId: string;
}

/** One of the menu's two lists under its heading, a radio item each. */
function Choices<Value extends string>({ title, values, names, chosen, fallback, onChoose, testId }: ChoicesProps<Value>) {
  return (
    <div role="group" aria-label={title} data-testid={testId}>
      <div className="pick-head" aria-hidden="true">
        {title}
      </div>
      {values.map((value) => (
        <button
          key={value}
          type="button"
          role="menuitemradio"
          aria-checked={value === chosen}
          className="menu-item pick-row"
          onClick={() => onChoose(value)}
          data-value={value}
          data-testid={`${testId}.item`}
        >
          <span className="pick-check">{value === chosen && <Check className="icon" aria-hidden="true" />}</span>
          <span className="grow">{names[value]}</span>
          {value === fallback && <span className="pick-default">Default</span>}
        </button>
      ))}
    </div>
  );
}
