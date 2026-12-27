/**
 * The transcript's sign (F165.2; the mockup's `txIcon` and `txSvg`), after the name of every row a press on
 * which reads a conversation in the drawer, always shown: a hint of what the press does, with no act of its
 * own. It stands in a table's cell, or in a chart's SVG at `x` and `y`.
 */

import { MessageSquareText } from 'lucide-react';
import { cn } from '@/lib/utils';

interface TranscriptSignProps {
  size?: number;
  x?: number;
  y?: number;
  className?: string;
}

export function TranscriptSign({ size = 13, className, ...at }: TranscriptSignProps) {
  return <MessageSquareText size={size} {...at} className={cn('txsign', className)} aria-hidden="true" data-testid="dashboard.transcript-sign" />;
}
