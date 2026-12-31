# The client package

`pilot-projects-client`, imported as `pilot_projects_client`, is [the external API](external-api.md) of this app
as Python: what the backend of another app, or a tool, calls it with (D428). It is a library of the app's, in
`apps/projects/libs/client/`, a uv project of its own.

It holds the external API only, never the one of the app's own screen, and nothing that answers in the app's
place: a test that needs these calls runs the real app. It takes httpx and pydantic along, no web framework and
no other library of Pilot's.

| Module | What is in it |
|---|---|
| `calls` | `Projects(url)`, the calls, and `Call`, how one is made |
| `errors` | what goes wrong with one: `NotLetInError`, `RefusedError` and `UnavailableError` |
| `projects`, `items`, `work`, `files`, `conversations` | the shapes of what is asked and answered, each field with what it means |

## A call

```python
projects = Projects("https://pilot.example.com")
call = Call(token, environment="example-env-1", session="tides", seconds=20)
work = projects.work_item(call, project="recipe-box", number=12)
```

`Projects` is made once, with the address of the backend or of Pilot's site, and any thread may call it. It
blocks until the answer is there, so an app with an event loop calls it on a thread.

**`Call` says as whom, from where and for how long.** It is the first argument of every method:

- `token`, the calling app's own, `None` where nobody signs in, as in the dev stack. The package gets none
  itself: an app has it from Core, by [Core's client
  package](../../core/docs/client-package.md#an-apps-own-token). It isn't shown where a `Call` is printed.
- `environment` and `session`, the environment that the call comes from and the session's name there. The calls
  on [conversations](external-api.md#the-conversations) need the first.
- `seconds`, how long the answer may take, 300 where nothing is said. At most five of them are for the
  connection.

| Method | The call |
|---|---|
| `projects`, `project`, `items`, `start_project` | the list, one project, its items, a start |
| `work_item` | one work item as it stands now |
| `folder`, `matching_files`, `file_text` | the projects' files |
| `start_conversation`, `conversations`, `conversation`, `send`, `reply`, `interrupt`, `end_conversation` | the conversations with Pilot |

**Every call is sent once.** One that got no answer may have been done all the same, and a second start would
make a second project, so whether to ask again is the caller's to decide.

## What goes wrong

| Raised | When | What it says |
|---|---|---|
| `NotLetInError` | a `401` or a `403`: the token is no good, or is nobody's whom these calls are for | `status`, `code` and `words`, the app's reason whole |
| `RefusedError` | any other `4xx` with a code: a value that the call doesn't take, a thing that isn't there, or one that this can't be done with | the same |
| `UnavailableError` | no answer that is of use: no connection, none in time, a `5xx`, or an answer that can't be read. A `404` without a code is one too, since an older app than the package answers so for a call that it doesn't have yet | what happened, in words |

A value that the app would refuse isn't checked before it is sent, so that the caller gets the app's own words.
A send that Pilot didn't get is none of these: it is a good answer with an `error`.

## Taking it, and changing it

**The backend takes it** by its path, and its routes use its shapes, so a change of one changes both ends.
**Another app takes it**, as [the fleet's MCP server](../../mcp/docs/server.md#a-call) does, by its name
and its path in that app's own `pyproject.toml`, with `projects` on the app's line in
`apps/dependencies.toml`
([`change-discipline.md`](../../../docs/change-discipline.md#what-an-app-takes-from-outside-its-folder)).
A dependency that it gains is locked in its own `uv.lock` and in that of each project that takes it.

Each app rolls out by itself, so an answer may be a newer app's: a field or a value that the package doesn't know
leaves the rest as good as it was. So a code of the record's, as a project's `state`, is any word here, and whoever
reads it says which it knows.

**A change of it** runs its own tests at a phase's gate, by the component `projects-libs:client`
([`suites.md`](../../../docs/suites.md#the-gate)), and in the build those and every suite and image of the apps that
use it ([`deployment.md`](../../../docs/deployment.md#the-parts-a-build-runs)).

## Testing it

`kc project test --project projects-libs:client` runs `tests/`, in seconds and with no service: what a `Call` sends,
what the shapes take, and that an answer of a newer app is read. The calls are proven where the app is, in
`backend/tests/test_client_package.py`, on the app's own routes over HTTP, with tokens that a real Core gives.
