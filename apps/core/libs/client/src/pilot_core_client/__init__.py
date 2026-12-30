"""Core's API for Pilot's other apps, as Python: the calls to Core,
`pilot_core_client.core`, what goes wrong with one, `pilot_core_client.errors`, the
shapes of what a sign-in is checked with, `pilot_core_client.sign_in`, of an app's own
token, `pilot_core_client.app_token`, of the Users, `pilot_core_client.people`, of the
events that tell of them, `pilot_core_client.events`, of how the apps are,
`pilot_core_client.apps`, of an event for the pages, `pilot_core_client.channels`, and of
the lists of what stands now, `pilot_core_client.lists`, the check of a token,
`pilot_core_client.tokens`, what an app keeps of Core's answers, `pilot_core_client.kept`:
that check, and its own token, and what an app sends to Core by itself: its events,
`pilot_core_client.channel_sender`, and its lists, `pilot_core_client.list_sender`.

Only the external API is in it, never that of Core's own screen, and nothing that
answers in Core's place. Core's own routes use its shapes, and each app rolls out by
itself, so an answer may be of a newer Core than the package: a field or a value that
it doesn't know leaves the rest as good as it was. It takes no web framework along."""
