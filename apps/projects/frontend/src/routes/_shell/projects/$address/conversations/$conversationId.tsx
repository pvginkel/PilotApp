/**
 * A conversation's address, under its project's, by its id, its session's (F150.24). The project's
 * route draws its timeline and opens the conversation's transcript over it where a work item's
 * session log opens (F69.1); this route draws nothing of its own.
 */

import { createFileRoute } from '@tanstack/react-router';

export const Route = createFileRoute('/_shell/projects/$address/conversations/$conversationId')({});
