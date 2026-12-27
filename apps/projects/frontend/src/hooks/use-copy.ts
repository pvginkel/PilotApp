/**
 * A copy to the clipboard as every copy button in the app answers it (F187.3, F187.4): once the
 * browser has it, a check in the button's icon's place for 1.5 s and a toast that it was copied; a
 * copy the browser refuses, an error toast and no check. A link goes as plain text and, as HTML,
 * under its thing's name, so that a card or a document takes the name as a link and a terminal the
 * link. One such toast shows at a time, a new copy's taking the last one's place.
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import { useToast } from '@/hooks/use-toast';

/** What a copy puts on the clipboard: text, or a thing's link and its name. */
export type Copied = string | { link: string; name: string };

/** How long the check stands once copied. */
const CHECKED_MS = 1500;

/** The copy's toast showing, which the next takes the place of. */
let copyToast: string | null = null;

const escaped = (text: string) => text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

function write(content: Copied): Promise<void> {
  if (typeof content === 'string') return navigator.clipboard.writeText(content);
  const { link, name } = content;
  return navigator.clipboard.write([
    new ClipboardItem({
      'text/plain': new Blob([link], { type: 'text/plain' }),
      'text/html': new Blob([`<a href="${escaped(link)}">${escaped(name)}</a>`], { type: 'text/html' }),
    }),
  ]);
}

/**
 * `copy` puts its content on the clipboard; `copied` holds for 1.5 s once it is there. `noun` names
 * what is copied in the toasts: "link", "action’s text".
 */
export function useCopy(noun: string) {
  const { showSuccess, showError, removeToast } = useToast();
  const [copied, setCopied] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);
  const say = useCallback(
    (show: (words: string) => string, words: string) => {
      if (copyToast !== null) removeToast(copyToast);
      copyToast = show(words);
    },
    [removeToast],
  );
  const copy = useCallback(
    (content: Copied) => {
      void write(content).then(
        () => {
          clearTimeout(timer.current);
          setCopied(true);
          timer.current = setTimeout(() => setCopied(false), CHECKED_MS);
          say(showSuccess, `${noun.charAt(0).toUpperCase()}${noun.slice(1)} copied`);
        },
        () => say(showError, `The browser refused to copy the ${noun}`),
      );
    },
    [noun, say, showSuccess, showError],
  );
  return { copied, copy };
}
