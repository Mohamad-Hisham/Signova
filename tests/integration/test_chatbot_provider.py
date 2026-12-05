"""Exercise the LangChain generation path against an HTTP provider fixture."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from langsmith import tracing_context

from Chatbot.service import AskRequest, build_chatbot


def test_chatbot_sends_retrieved_facts_and_recovers_from_provider_failure():
    """Verify that the chatbot sends retrieved facts to a local provider, skips generation for
    unrelated questions, and falls back after provider failure.
    """
    requests = []

    class Provider(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            """Suppress the HTTP fixture server's default request log.

            :param _args: Logging format and arguments supplied by the request handler.
            """
            pass

        def do_POST(self):
            """Record the submitted completion request, return one scripted reply, and simulate an
            outage on later requests.
            """
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append((self.path, payload))
            if len(requests) > 1:
                self.send_error(503)
                return
            response = json.dumps(
                {
                    "id": "chatcmpl-test",
                    "object": "chat.completion",
                    "created": 1,
                    "model": "local-fixture",
                    "choices": [
                        {
                            "index": 0,
                            "message": {
                                "role": "assistant",
                                "content": "You can practice the 30 supported signs in Word Translator.",
                            },
                            "finish_reason": "stop",
                        }
                    ],
                }
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)

    with ThreadingHTTPServer(("127.0.0.1", 0), Provider) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tracing_context(enabled=False):
                chatbot = build_chatbot(
                    "local-fixture", f"http://127.0.0.1:{server.server_port}/v1"
                )
                assert not chatbot.invoke(
                    AskRequest(question="Explain quantum gravity")
                ).answered
                question = AskRequest(question="How many words can I sign?")
                answer = chatbot.invoke(question)
                assert (
                    answer.answer
                    == "You can practice the 30 supported signs in Word Translator."
                )
                assert answer.sources[0].href == "/translator/words"
                path, payload = requests[0]
                assert path == "/v1/chat/completions"
                assert (
                    "recognizes 30 isolated signs" in payload["messages"][0]["content"]
                )
                fallback = chatbot.invoke(question)
                assert (
                    fallback.answered
                    and "recognizes 30 isolated signs" in fallback.answer
                )
                assert fallback.sources == answer.sources
                assert len(requests) == 2
        finally:
            server.shutdown()
            thread.join(timeout=2)
