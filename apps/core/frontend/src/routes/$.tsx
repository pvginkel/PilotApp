/** Every address that no screen of the page's own has. One of an app's shows that app's frame (shell.tsx), and this is for the rest. */

import { createFileRoute } from '@tanstack/react-router';
import { usePlace } from '@/lib/address';
import { isProfile } from '@/lib/profile-address';

export const Route = createFileRoute('/$')({
  component: NotFound,
});

function NotFound() {
  // The page is at another address at once, and the router draws its screen a moment later.
  return isProfile(usePlace().href) ? null : <p>Not Found</p>;
}
