/**
 * The tiny app's page, which says what an app in a frame knows and keeps: where it is, how the person came there and
 * with which note, whether it is shown, whether it is on a phone and by which width, a field whose words are there for
 * as long as the page is, which has the focus from the start at an address to write at, a popover that Esc and a press
 * beside it close, one in the shell's page too, and a list that Esc alone closes. Its links and its buttons move in the
 * browser's history as an app does (history.ts), it follows the harbour's logs (logs.tsx), and it asks things of the
 * shell's page (asks.tsx). At an address of their own it has the person's messages (messages.tsx). For a new version of
 * itself it is loaded again (release.ts), and it hears of a phone's keyboard.
 */

import { useState, useSyncExternalStore, type MouseEvent } from 'react';
import { Link, type HistoryState } from '@tanstack/react-router';
import type { Frame } from 'pilot-core-frame';
import { LAYERS, Popover, useEscape, usePhone } from 'pilot-ui';
import { Asks } from './asks';
import { LOG, useShipsHistory } from './history';
import { Logs } from './logs';
import { Messages } from './messages';
import { useRelease } from './release';

/** What the app keeps at an entry, in its own order, without what the router does; a long log by whether it is whole. */
function noteIn({ overHome, overList, over, picker, tab, log }: HistoryState): string {
  const whole = log && (JSON.stringify(log) === JSON.stringify(LOG) ? 'whole' : 'not whole');
  return JSON.stringify({ overHome, overList, over, picker, tab, log: whole });
}

/** The cargo's list, which stands until Esc closes it, whatever is pressed beside it. */
function Cargo() {
  const [open, setOpen] = useState(false);
  useEscape(LAYERS.sheet, open, () => setOpen(false));
  return (
    <>
      <button type="button" onClick={() => setOpen(true)}>
        Cargo
      </button>
      {open && <span data-testid="tiny.cargo">Salt and wool</span>}
    </>
  );
}

export function Page({ name, frame }: { name: string; frame: Frame }) {
  const { history, arrival, loadedAt, shown, keyboardUp } = frame;
  const version = useRelease(name, frame);
  const keyboard = useSyncExternalStore(keyboardUp.onChange, keyboardUp.read);
  const phone = usePhone();
  const [width] = useState(() => window.innerWidth);
  const isShown = useSyncExternalStore(shown.onChange, shown.read);
  const { href, pathname, state } = useSyncExternalStore(history.subscribe, () => history.location);
  const { next, openPicker, keepTab, openLog, goInstead } = useShipsHistory(name, frame);
  const elsewhere = name === 'harbour' ? '/lighthouse/lamp?by=night#log/{a}' : '/harbour/ships/9';
  const goElsewhere = (event: MouseEvent) => {
    event.preventDefault();
    history.push(elsewhere, {});
  };
  return (
    <div className="page">
      <h1 data-testid="tiny.name">{name}</h1>
      <p data-testid="tiny.address">{href}</p>
      <p data-testid="tiny.came">
        {arrival()} at {state.__TSR_index}, loaded at {loadedAt}
      </p>
      <p data-testid="tiny.note">{noteIn(state)}</p>
      <p>
        <span data-testid="tiny.version">Version {version}</span>, <span data-testid="tiny.shown">{isShown ? 'shown' : 'hidden'}</span>,{' '}
        <span data-testid="tiny.keyboard">{keyboard ? 'the keyboard is up' : 'no keyboard'}</span>
      </p>
      <p data-testid="tiny.screen">
        {phone ? 'on a phone' : 'not on a phone'}, {width} wide at first
      </p>
      <label>
        Words
        <input className="field" autoFocus={pathname.endsWith('/write')} data-testid="tiny.words" />
      </label>
      <div className="opens">
        <Popover
          label="The manifest"
          className="manifest"
          testId="tiny.manifest"
          trigger={({ toggle }) => (
            <button type="button" onClick={toggle}>
              Manifest
            </button>
          )}
        >
          Tea and rope
        </Popover>
        <Cargo />
      </div>
      {/* Plain ones, which no router takes. */}
      <a href="/harbour/ships/7">Ship 7</a>
      <a href="/lighthouse/lamp">The lamp</a>
      <Link to={`/${name}/ships/8`} state={next(phone && state.overHome === true ? { overList: true } : {})}>
        Ship 8
      </Link>
      <Link to={`/${name}/messages`}>Messages</Link>
      <a href={elsewhere} onClick={goElsewhere}>
        Elsewhere
      </a>
      <button type="button" onClick={() => history.back()}>
        Back
      </button>
      <button type="button" onClick={openPicker}>
        Open the picker
      </button>
      <button type="button" onClick={keepTab}>
        Keep the tab
      </button>
      <button type="button" onClick={openLog}>
        Open the log
      </button>
      {state.over !== undefined && (
        <button type="button" onClick={() => goInstead(`/${name}/ships/6`)}>
          Ship 6 instead
        </button>
      )}
      {pathname.endsWith('/messages') && <Messages frame={frame} />}
      <Logs frame={frame} />
      <Asks name={name} pathname={pathname} frame={frame} />
    </div>
  );
}
