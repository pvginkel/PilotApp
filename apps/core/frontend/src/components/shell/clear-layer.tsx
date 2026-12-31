/**
 * A clear layer over the apps' frames while a menu, a popover or a dialog of the page's own is open (D475). A press in a
 * frame is the app's, and this page hears nothing of it: with the layer it lands here, closes what is open and does nothing
 * else, as a press anywhere beside it. That closes as the press begins, so the layer stays until the press is over, or
 * the app would get the rest of it.
 */

import { useEffect, useState } from 'react';
import { useAnythingOpen } from 'pilot-ui';

/**
 * How long after the button or the finger is up a press can still have its click, in milliseconds. A finger's comes in a
 * task of its own, and a press that was held or moved has none.
 */
const CLICK_MS = 500;

export function ClearLayer() {
  const open = useAnythingOpen();
  const [pressed, setPressed] = useState(false);
  useEffect(() => {
    if (!open) return undefined;
    const begins = () => setPressed(true);
    window.addEventListener('pointerdown', begins, true);
    return () => window.removeEventListener('pointerdown', begins, true);
  }, [open]);
  useEffect(() => {
    if (!pressed) return undefined;
    let timer: ReturnType<typeof setTimeout>;
    const over = () => setPressed(false);
    const up = () => {
      timer = setTimeout(over, CLICK_MS);
    };
    window.addEventListener('pointerup', up, true);
    window.addEventListener('click', over, true);
    window.addEventListener('pointercancel', over, true);
    return () => {
      clearTimeout(timer);
      window.removeEventListener('pointerup', up, true);
      window.removeEventListener('click', over, true);
      window.removeEventListener('pointercancel', over, true);
    };
  }, [pressed]);
  if (!open && !pressed) return null;
  // The focus stays where it is, which is in the frame again by then.
  return <div className="clear-layer" onMouseDown={(event) => event.preventDefault()} data-testid="shell.clear-layer" />;
}
