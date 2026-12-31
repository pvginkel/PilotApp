/** The page's title, which a browser's tab has: the one that the app in the frame that shows gives, else the page's own. */

import { useEffect } from 'react';

/** As the page is served (index.html). */
const OWN_TITLE = document.title;

export function usePageTitle(title: string = OWN_TITLE): void {
  useEffect(() => {
    document.title = title;
  }, [title]);
}
