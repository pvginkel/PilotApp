/** Core's channels on which the page's server tells what the page shows, by their names (docs/core.md, "Its events on Core's channels"). */

/** `project_changed`, of every project. */
export const PROJECTS = 'projects/projects';

/** `work_moved`, of the work items of one project. */
export const feedOf = (projectId: string): string => `projects/project-${projectId}/feed`;

/** `session`, each frame of one Session. */
export const sessionOf = (sessionId: string): string => `projects/session-${sessionId}`;

/** `standalone_chat_changed`, of every chat of Chat's, but for a read mark's. */
export const CHATS = 'projects/chats';

/** `standalone_chat_changed`, of the read marks of the person with the handle. */
export const marksOf = (handle: string): string => `projects/chats/${handle}`;

/** `conditions_changed`, of what holds all work. */
export const CONDITIONS = 'projects/conditions';

/** `fleet_changed` and `environment_start_ended`. */
export const ENVIRONMENTS = 'projects/environments';

/** `collection_changed`, of what the collector published. */
export const COLLECTION = 'projects/collection';

/** `task_event`, of the tasks that a page asked for with the id. */
export const tasksOf = (requestId: string): string => `projects/page-${requestId}/tasks`;
