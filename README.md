# Pilot

Pilot is the project manager: it owns multi-step work front to end across the KubeCoder fleet, and
the operator decides and does only what their hands must. This repository is the app. Its specs
and slices are in `pvginkel/PilotAppSpecs`, its deploy chart in `pvginkel/PilotDeploy`, and the
store environment's repository in `pvginkel/PilotProjects`.

**Status**: version 1 is in production; development continues.

One append-only timeline per managed project shows its work, its decision documents and their asks, and a side
chat talks to Pilot's brain, a headless Claude Code session in the store environment; beside the projects, Chat
holds chats on no project, with Claude in a fleet environment or with Pilot, and a dashboard reads what the
fleet's Claude Code work cost from its transcripts. Pilot's site serves each fleet environment's VS Code too, to
whoever is signed in. The app is a Flask backend with Pilot's MCP server beside it, a React + Vite frontend, the
editors' proxy, which carries the environments' VS Codes, `pilot-sync`, the store environment's sync sidecar,
and the collector, which reads the fleet's Claude Code transcripts. It is built on the ModernAppTemplate stack
(Flask on PostgreSQL, React + Vite, Playwright), with Vitest for the frontend's unit tests. It is one of three
apps that run from this repository, in `apps/projects/`. Another is Core, in `apps/core/`, the app that Pilot's
other apps are to stand on, from the same stack: its page server, an nginx, stands in front of the app, where
Pilot's address leads, and passes the site on to it, and its Flask backend has Pilot's users and signs them in,
through Keycloak. It also hands what another app's backend has for the open pages on to them, and keeps what
such an app says stands now, the dots in the navigation and the conditions of the gold bar. The app in
`apps/projects/` sends it all of that. Core's own page, in React, is the shell, which has the bar, the sign-in
and the address bar and shows each app's page in a frame. No address leads to it, and the app in
`apps/projects/` has its own. An app that needs the users keeps a copy, which follows Core's events. The third,
in `apps/mcp/`, is the fleet's MCP server, a small Python service with no database and no page: its tools let
any Claude session of the fleet read Pilot's projects and what their work cost, start one and talk with Pilot,
each a call to the app. Of a further app, Agents, there is one React library, in `apps/agents/`: the usage ring,
which today's page mounts. Its backend is built inside the app in `apps/projects/` first, behind a line of its
own: it has the fleet's environments, and a lease keeps each one that is needed. What the apps share is in
`libs/`: `pilot-platform`, by which one follows another's events, `pilot-ui`, the React parts that every app's screen needs, its colours and type, buttons, menus, dialogs
and toasts, `pilot-dsl`, which reads and writes the documents, and `pilot-scenario`, the invented fleet that the
tests and the development data are made of. CI builds the apps and Argo CD deploys them: every green build, but
one of docs or environment configuration alone, to the dev stage at `https://pilot-dev.home`, and production at
`https://pilot.ginbov.nl` when the operator promotes one ([`docs/deployment.md`](docs/deployment.md)). The topic
docs under [`apps/projects/docs/`](apps/projects/docs/), [`apps/core/docs/`](apps/core/docs/),
[`apps/mcp/docs/`](apps/mcp/docs/) and [`apps/agents/docs/`](apps/agents/docs/) describe each part of the apps
as built, and those under [`docs/`](docs/) the whole repository.
