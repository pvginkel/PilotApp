"""What each of Pilot's apps does the same way with a database of its own. It takes from
no app and names none, so what one app is to another, as where it is and what it signs
in with, an app hands it.

`pilot_platform.events` is an app's events, by which the apps that follow it learn of a
change: the saving of one with the change it tells of, `pilot_platform.events.saved`, the
stream of them, `pilot_platform.events.stream`, the following of another app's,
`pilot_platform.events.following`, and the clean-up, `pilot_platform.events.clean_up`."""
