/** The document a text is the prose of, for the Markdown under it (markdown.tsx). */

import { createContext } from 'react';

/** The link of the document whose prose the texts under it draw, whose blocks `[D2](#D2)` names. */
export const ProseOfContext = createContext<string | null>(null);
