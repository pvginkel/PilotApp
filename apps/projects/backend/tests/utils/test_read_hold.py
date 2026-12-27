"""The hold a spec puts on a read (app/utils/read_hold.py): held, a read
waits until the hold ends; not held, it goes on at once."""

from app.utils.read_hold import ReadHold
from tests.support.locks import in_thread


class TestReadHold:
    def test_not_held_a_read_goes_on_at_once(self) -> None:
        hold = ReadHold()

        assert not hold.held
        in_thread(hold.wait).result()

    def test_held_a_read_waits_until_the_hold_ends(self) -> None:
        hold = ReadHold()
        hold.hold(True)

        waiting = in_thread(hold.wait)
        waiting.thread.join(0.2)

        assert hold.held
        assert waiting.thread.is_alive()
        hold.hold(False)
        waiting.result()
        assert not hold.held
