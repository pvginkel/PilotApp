"""Core's API for Pilot's other apps, as Python: the shape of what a sign-in is
checked with, `pilot_core_client.sign_in`, and the check of a token by it,
`pilot_core_client.tokens`.

Only the external API is in it, never that of Core's own screen, and nothing that
answers in Core's place. Core's own routes use its shapes, and each app rolls out by
itself, so an answer may be of a newer Core than the package: a field or a value that
it doesn't know leaves the rest as good as it was. It takes no web framework along."""
