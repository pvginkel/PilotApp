/**
 * A reference (reference.tsx) with what its link names, read (use-permalink.ts): what the page's
 * texts draw a link of Pilot's own with.
 */

import { useRouter } from '@tanstack/react-router';
import { Reference, type ReferenceProps } from '@/components/shared/reference';
import { usePermalink } from '@/hooks/use-permalink';
import { thingOrNothingAt } from '@/lib/thing-addresses';

export function ReadReference(props: Omit<ReferenceProps, 'read' | 'brokenAt'>) {
  const read = usePermalink(props.href);
  const router = useRouter();
  return <Reference {...props} read={read} brokenAt={(href) => thingOrNothingAt(router, href)} />;
}
