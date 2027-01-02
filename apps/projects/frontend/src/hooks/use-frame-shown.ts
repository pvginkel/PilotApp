/** Whether the shell shows the page's frame, which it keeps hidden while another screen of Pilot's shows, as its own profile page. */

import { useSyncExternalStore } from 'react';
import { frame } from '@/lib/frame';

export function useFrameShown(): boolean {
  const { read, onChange } = frame().shown;
  return useSyncExternalStore(onChange, read);
}
