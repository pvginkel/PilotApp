"""Chat's chats, on no project, as the browsers read them (DB decision 93;
F182.13)."""

import uuid
from typing import Literal

from pydantic import BaseModel, Field

StandaloneChatChange = Literal[
    "made", "turn_began", "turn_ended", "closed", "titled", "bound"
]
"""What moved in a chat: made by its first Send, a turn of it begun by a later
send, a turn of it ended, however it ended, its run closed, its title
changed, or it bound to another environment, by the store's switch."""


class StandaloneChatChangedSchema(BaseModel):
    """The payload of `standalone_chat_changed`: a chat moved, and an open
    list or view of it reads it again. Every person hears of it, and no
    project's event names a chat."""

    chat_id: uuid.UUID = Field(description="The chat's id, its address")
    change: StandaloneChatChange = Field(description="What moved")
