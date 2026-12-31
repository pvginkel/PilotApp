/** Every address that no screen of the page's own has. One of an app's shows that app's frame (shell.tsx), and this is for the rest. */

import { createFileRoute } from '@tanstack/react-router';

export const Route = createFileRoute('/$')({
  component: () => <p>Not Found</p>,
});
