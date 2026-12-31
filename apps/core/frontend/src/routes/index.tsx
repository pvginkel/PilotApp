/** Pilot's bare address, which leads to the first entry of the navigation, with all that stands behind it as it was written. */

import { useLayoutEffect } from 'react';
import { createFileRoute } from '@tanstack/react-router';
import { browserHistory } from '@/lib/address';
import { ENTRIES } from '@/lib/apps';

export const Route = createFileRoute('/')({
  component: BareAddress,
});

function BareAddress() {
  useLayoutEffect(() => {
    const { pathname, href } = browserHistory.location;
    if (pathname === '/') browserHistory.replace(ENTRIES[0].address + href.slice(1), {});
  }, []);
  return null;
}
