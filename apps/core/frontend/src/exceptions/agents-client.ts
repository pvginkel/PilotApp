/**
 * The client of Agents' internal API that this page hands the usage ring (F196), which is Agents' and comes from its
 * library, pilot-agents-ui. The pattern is that of a component that calls its owner: from whichever app's page it is
 * built into, it calls the app that it belongs to, by a client that the page hands it (D450). There is no Agents yet, and
 * its calls lead to today's app until there is.
 *
 * They are plain functions and no hooks: the library makes a query and mutations of them, whose refusals the query client
 * toasts (UI-2). A write ends once the usage is read again, and the gold bar's conditions come by Core. The events of a
 * test are `shell.usage`'s for the read, and those of the forms `shell.usage.give` and `shell.usage.take-back`.
 */

import type { AgentsClient } from 'pilot-agents-ui';
import { answerOf, projects, written } from '@/exceptions/projects-client';
import { queryClient } from '@/lib/query-client';
import { beginUiState, endUiState } from '@/lib/test/ui-state';

const readAgain = () => queryClient.invalidateQueries({ queryKey: ['agents'] });

export const agents: AgentsClient = {
  usage: async () => {
    beginUiState('shell.usage');
    try {
      return await answerOf(projects.GET('/api/projects/ui/usage'));
    } finally {
      endUiState('shell.usage');
    }
  },
  giveOverrule: (overrule) =>
    written('shell.usage.give', { kind: overrule.kind }, async () => {
      await answerOf(projects.POST('/api/projects/ui/quota-overrules', { body: overrule }));
      await readAgain();
    }),
  takeBackOverrule: (id) =>
    written('shell.usage.take-back', { overrule: id }, async () => {
      await answerOf(projects.POST('/api/projects/ui/quota-overrules/{overrule_id}/take-back', { params: { path: { overrule_id: id } } }));
      await readAgain();
    }),
};
