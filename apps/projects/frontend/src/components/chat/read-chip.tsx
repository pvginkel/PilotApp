/** A chip of the composer's field (chat-field.tsx) with what its link names, read (use-permalink.ts): what the composer draws a chip with. */

import { usePermalink } from '@/hooks/use-permalink';
import { ThingChip, type ChipProps } from './chat-field';

export function ReadChip(props: ChipProps) {
  return <ThingChip {...props} read={usePermalink(props.link)} />;
}
