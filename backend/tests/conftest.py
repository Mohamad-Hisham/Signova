"""Match the event loop selected by Uvicorn on the current platform."""

import asyncio
import socket
from asyncio import new_event_loop
from contextlib import asynccontextmanager

import pytest
import uvicorn


def pytest_asyncio_loop_factories():
    try:
        from uvloop import new_event_loop as uvloop_factory
    except ImportError:
        return {"asyncio": new_event_loop}
    return {"uvloop": uvloop_factory}


@pytest.fixture
def serve_backend():
    @asynccontextmanager
    async def serve(app):
        with socket.socket() as listener:
            try:
                listener.bind(("127.0.0.1", 0))
            except PermissionError:
                pytest.skip("The current environment blocks loopback listening")
            listener.listen()
            server = uvicorn.Server(
                uvicorn.Config(
                    app,
                    lifespan="on",
                    log_level="error",
                    access_log=False,
                    ws_max_size=262_144,
                    ws_max_queue=1,
                    ws_per_message_deflate=False,
                    timeout_graceful_shutdown=2,
                )
            )
            task = asyncio.create_task(server.serve(sockets=[listener]))
            try:
                async with asyncio.timeout(10):
                    while not server.started:
                        if task.done():
                            await task
                            pytest.fail("Uvicorn stopped before startup completed")
                        await asyncio.sleep(0.01)
                yield f"127.0.0.1:{listener.getsockname()[1]}"
            finally:
                server.should_exit = True
                await asyncio.wait_for(task, timeout=5)

    return serve
