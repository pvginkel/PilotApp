"""Projects' API for Pilot's other apps and for the tools, as Python: the calls to
Projects, `pilot_projects_client.calls`, what goes wrong with one,
`pilot_projects_client.errors`, and the shapes of what is asked and answered: those of the
projects, `pilot_projects_client.projects`, of their items,
`pilot_projects_client.items`, of the work items, `pilot_projects_client.work`, of the
projects' files, `pilot_projects_client.files`, and of the conversations with Pilot,
`pilot_projects_client.conversations`.

Only the external API is in it, never that of Projects' own screen, and nothing that
answers in Projects' place. Projects' own routes use its shapes, and each app rolls out by
itself, so an answer may be of a newer Projects than the package: a field or a value that
it doesn't know leaves the rest as good as it was. It takes no web framework along."""
