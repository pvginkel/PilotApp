/**
 * The tiny app's page, which says what an app in a frame knows and keeps: where it is, whether it is shown, whether
 * it is on a phone and by which width, and a field whose words are there for as long as the page is.
 */

import { useState, useSyncExternalStore } from 'react';
import type { Frame } from 'pilot-core-frame';
import { usePhone } from 'pilot-ui';

export function Page({ name, frame: { history, shown } }: { name: string; frame: Frame }) {
  const phone = usePhone();
  const [width] = useState(() => window.innerWidth);
  const isShown = useSyncExternalStore(shown.onChange, shown.read);
  return (
    <div className="page">
      <h1 data-testid="tiny.name">{name}</h1>
      <p data-testid="tiny.address">{history.location.href}</p>
      <p data-testid="tiny.shown">{isShown ? 'shown' : 'hidden'}</p>
      <p data-testid="tiny.screen">
        {phone ? 'on a phone' : 'not on a phone'}, {width} wide at first
      </p>
      <label>
        Words
        <input className="field" data-testid="tiny.words" />
      </label>
      {/* Plain ones, which no router takes. */}
      <a href="/harbour/ships/7">Ship 7</a>
      <a href="/lighthouse/lamp">The lamp</a>
    </div>
  );
}
