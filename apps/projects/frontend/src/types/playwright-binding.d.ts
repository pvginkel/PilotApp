import type { TestEvent } from '@/lib/test/test-events';

declare global {
  interface ImportMetaEnv {
    readonly VITE_TEST_MODE: 'true' | 'false';
  }
}

type TestModeEnabled = Extract<ImportMetaEnv['VITE_TEST_MODE'], 'true'> extends never ? false : true;

type PlaywrightEventBinding = TestModeEnabled extends true
  ? (event: TestEvent) => void | Promise<void>
  : never;

declare global {
  /** Channels of Core's that a part of the page follows, and whether it misses none of their events now (`lib/channels.ts`). */
  interface FollowedChannels {
    channels: readonly string[];
    live: boolean;
  }

  interface Window {
    __playwright_emitTestEvent?: PlaywrightEventBinding;
    __followedChannels?: () => FollowedChannels[];
    /** How many queries of the page's are being read. */
    __queriesUnderWay?: () => number;
  }
}

export {};
