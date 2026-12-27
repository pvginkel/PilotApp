/** An environment of the fleet as KubeCoder's API gives it through Pilot's, invented, each test's own fields over it. */

import type { FleetEnvironment } from '@/lib/fleet';

/** An environment of yours, running, in normal mode with no issue, named as its id unless the test names it. */
export function environment(id: string, over: Partial<FleetEnvironment> = {}): FleetEnvironment {
  return {
    env_id: id,
    name: id,
    repo: 'example/Example',
    ref: 'main',
    profile: 'default',
    status: 'running',
    status_reason: null,
    mode: 'normal',
    managed_by: null,
    issues: [],
    ports: [],
    services: [],
    setup: null,
    editor: { opens: null, state: 'none' },
    ...over,
  };
}
