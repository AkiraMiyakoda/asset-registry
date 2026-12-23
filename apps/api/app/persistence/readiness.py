"""Bound synchronous database checks with a disposable subprocess."""

import asyncio
import logging
import sys

from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.persistence.database import (
    VERSION_SCHEMA,
    DatabaseSettings,
    alembic_config,
    create_database_engine,
)

# Leave one second of the five-second response budget for kill and reap.
PROBE_EXECUTION_SECONDS = 4
REQUEST_WAIT_SECONDS = 5
MAX_WAITERS = 16
logger = logging.getLogger(__name__)


class ReadinessProbe:
    def __init__(self) -> None:
        self._active: asyncio.Task[bool] | None = None
        self._waiters = 0
        self._closed = False

    async def check(self) -> bool:
        if self._closed:
            return False
        if self._waiters >= MAX_WAITERS:
            logger.warning("Readiness waiter limit reached")
            return False

        if self._active is None or self._active.done():
            self._active = asyncio.create_task(self._run())
            self._active.add_done_callback(self._log_result)
        task = self._active
        self._waiters += 1
        try:
            async with asyncio.timeout(REQUEST_WAIT_SECONDS):
                # A caller's cancellation must leave the shared probe running.
                return await asyncio.shield(task)
        except TimeoutError:
            logger.warning("Readiness request deadline exceeded")
            return False
        except Exception:
            # The shared task's callback records the exception once for all callers.
            return False
        finally:
            self._waiters -= 1

    async def close(self) -> None:
        self._closed = True
        if self._active is not None:
            await asyncio.shield(self._active)

    @staticmethod
    def _log_result(task: asyncio.Task[bool]) -> None:
        if task.cancelled():
            return
        error = task.exception()
        if error is not None:
            logger.error("Readiness probe failed unexpectedly", exc_info=error)
        elif not task.result():
            logger.warning("Database readiness probe did not pass")

    @staticmethod
    async def _run() -> bool:
        process: asyncio.subprocess.Process | None = None
        try:
            async with asyncio.timeout(PROBE_EXECUTION_SECONDS):
                process = await asyncio.create_subprocess_exec(
                    sys.executable,
                    "-m",
                    __name__,
                    stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                return await process.wait() == 0
        except (TimeoutError, OSError):
            return False
        finally:
            if process is not None and process.returncode is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
                await process.wait()


def database_ready() -> bool:
    settings = DatabaseSettings.from_environment()
    if settings is None:
        return False

    expected = set(ScriptDirectory.from_config(alembic_config()).get_heads())
    engine = create_database_engine(settings, readiness=True)
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            migration = MigrationContext.configure(
                connection, opts={"version_table_schema": VERSION_SCHEMA}
            )
            return set(migration.get_current_heads()) == expected
    except SQLAlchemyError:
        return False
    finally:
        engine.dispose()


if __name__ == "__main__":
    sys.exit(0 if database_ready() else 1)
