/** Pilot's bare address, whose screen is empty. */

import { createFileRoute } from '@tanstack/react-router';

export const Route = createFileRoute('/')({
  component: () => null,
});
