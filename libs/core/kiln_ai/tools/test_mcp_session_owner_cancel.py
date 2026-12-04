import asyncio
import unittest

from kiln_ai.tools.mcp_session_manager import _SessionOwner


class TestSessionOwnerCancellation(unittest.IsolatedAsyncioTestCase):
    async def test_cancelling_opener_cancels_owner_initialization(self):
        owner = _SessionOwner()
        started = asyncio.Event()
        cleaned_up = asyncio.Event()
        create_cancelled = asyncio.Event()

        async def create(stack):
            stack.callback(cleaned_up.set)
            started.set()
            try:
                # Simulates a session.initialize() that hangs.
                await asyncio.sleep(30)
            except asyncio.CancelledError:
                create_cancelled.set()
                raise

        opener = asyncio.create_task(owner.open(create))
        await started.wait()
        opener.cancel()

        # Cancellation must not wait for initialization to finish or time out.
        done, _ = await asyncio.wait({opener}, timeout=2)
        self.assertTrue(done, "cancellation was delayed by owner initialization")
        self.assertTrue(opener.cancelled())

        self.assertTrue(create_cancelled.is_set())
        self.assertTrue(cleaned_up.is_set())
        assert owner._task is not None
        self.assertTrue(owner._task.done())

    async def test_successful_session_stays_alive_until_aclose(self):
        owner = _SessionOwner()
        cleaned_up = asyncio.Event()
        session = object()

        async def create(stack):
            stack.callback(cleaned_up.set)
            return session

        result = await owner.open(create)  # type: ignore[arg-type]
        self.assertIs(result, session)
        await asyncio.sleep(0.05)
        self.assertFalse(cleaned_up.is_set())

        await owner.aclose()
        self.assertTrue(cleaned_up.is_set())


if __name__ == "__main__":
    unittest.main()
