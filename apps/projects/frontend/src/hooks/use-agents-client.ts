/**
 * The client of Agents' internal API that this page hands the usage ring (F196), which is Agents' and comes from
 * its library, pilot-agents-ui. The pattern is that of a component that calls its owner: from whichever app's page
 * it is built into, it calls the app that it belongs to, by a client that the page hands it (the library's
 * page.ts). There is no Agents yet, and its calls lead to this app's own backend until there is.
 *
 * They are plain functions and no hooks: the library makes a query and mutations of them, whose refusals the
 * query client toasts (UI-2). A write is one as any other of the page's (scripts/generate-api.js): it names the
 * page as its sender, and ends once the page's queries are read again. The events of a test are `shell.usage`'s
 * for the read, and those of the forms `shell.usage.give` and `shell.usage.take-back`.
 */

import { useMemo } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import type { AgentsClient } from 'pilot-agents-ui';
import { written } from '@/hooks/use-item-writes';
import { toApiError } from '@/lib/api/api-error';
import { api } from '@/lib/api/client';
import { READ_AFTER_A_WRITE, SENDER } from '@/lib/api/generated/hooks';
import { beginUiState, endUiState } from '@/lib/test/ui-state';

const headers = { 'X-Sender': SENDER };

export function useAgentsClient(): AgentsClient {
  const queryClient = useQueryClient();
  return useMemo(
    () => ({
      usage: async () => {
        beginUiState('shell.usage');
        try {
          const { data, error, response } = await api.GET('/api/projects/ui/usage');
          if (error !== undefined) throw toApiError(error, response.status);
          return data;
        } finally {
          endUiState('shell.usage');
        }
      },
      giveOverrule: (overrule) =>
        written('shell.usage.give', { kind: overrule.kind }, async () => {
          const { error, response } = await api.POST('/api/projects/ui/quota-overrules', { body: overrule, headers });
          if (error !== undefined) throw toApiError(error, response.status);
          await queryClient.invalidateQueries(READ_AFTER_A_WRITE);
        }),
      takeBackOverrule: (id) =>
        written('shell.usage.take-back', { overrule: id }, async () => {
          const options = { params: { path: { overrule_id: id } }, headers };
          const { error, response } = await api.POST('/api/projects/ui/quota-overrules/{overrule_id}/take-back', options);
          if (error !== undefined) throw toApiError(error, response.status);
          await queryClient.invalidateQueries(READ_AFTER_A_WRITE);
        }),
    }),
    [queryClient],
  );
}
