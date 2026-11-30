# Backend tests

From the repository root, with the backend runtime installed:

```bash
python -m pytest backend
python -m pytest backend -m performance -s
```

| Suite | Coverage |
| --- | --- |
| [Unit](unit/) | Session lifetimes, command replay, rate limits, transcript state and rendering, stability gates, timeouts, model loading and evidence validation |
| [Integration](integration/) | REST schemas and errors, CORS, initialization and cleanup, catalogue and all media, session and transcript commands, WebSocket authentication and frame handling, reconnects and stale results |
| [Uvicorn transport](integration/test_server.py) | One real HTTP and WebSocket session through every REST route, including a concurrent confirmation check |
| [Performance](performance/test_runtime_performance.py) | Local startup, 384 HTTP reads from eight concurrent tasks and ten paced real alphabet frames with end-to-end confirmation |

Loopback tests bind a temporary port. The native alphabet checks require the local weights and inference dependencies. Word tests use temporary weights and scripted recognition events. Sign Library tests cover all catalogue IDs and decode all 31 packaged photos. The tests check video URLs and source IDs locally. The third-party host is excluded from automated test dependencies.

Performance output includes app startup after runtime imports and p95 latency. It describes a single-worker loopback run. It does not measure external network latency, long-running capacity, or word-model accuracy.
