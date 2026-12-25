"""A minimal LLM-gateway-shaped HTTP service on the standard library (one thread per connection).
Per request: parse the JSON chat request, count prompt tokens (GIL released), record and encode one
OTLP span holding the prompt (as a tracing exporter would), and return a mocked completion.

env: PORT (8080), TRACE (1), DELAY_MS (0, simulated upstream wait)
GET /stats returns process CPU seconds and the request count."""
import json, os, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from tokenizers import Tokenizer
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult
from opentelemetry.exporter.otlp.proto.common.trace_encoder import encode_spans

HERE = os.path.dirname(os.path.abspath(__file__))
TOK = Tokenizer.from_file(os.path.join(HERE, "tokenizer.json"))
TRACE = os.environ.get("TRACE", "1") == "1"
DELAY = float(os.environ.get("DELAY_MS", "0")) / 1000
COMPLETION = open(os.path.join(HERE, "corpus.txt"), encoding="utf-8").read()[:1024]


class Encode(SpanExporter):
    bytes_out = 0

    def export(self, spans):
        Encode.bytes_out += len(encode_spans(spans).SerializeToString())
        return SpanExportResult.SUCCESS


tp = TracerProvider()
tp.add_span_processor(SimpleSpanProcessor(Encode()))
tracer = tp.get_tracer("svc")
count = 0
lock = threading.Lock()


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True  # headers and body go out in separate writes; Nagle + delayed ACK adds ~40 ms

    def log_message(self, *a):
        pass

    def reply(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.reply({"cpu": time.process_time(), "requests": count})

    def do_POST(self):
        global count
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        prompt = req["messages"][-1]["content"]
        n = len(TOK.encode_batch([prompt])[0].ids)
        if DELAY:
            time.sleep(DELAY)
        if TRACE:
            with tracer.start_as_current_span("chat " + req.get("model", "m")) as sp:
                sp.set_attributes({"gen_ai.operation.name": "chat", "gen_ai.request.model": req.get("model", "m"),
                                   "gen_ai.usage.input_tokens": n, "gen_ai.usage.output_tokens": 256,
                                   "gen_ai.prompt": prompt, "gen_ai.completion": COMPLETION})
        with lock:
            count += 1
        self.reply({"id": f"r{count}", "object": "chat.completion",
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": COMPLETION}}],
                    "usage": {"prompt_tokens": n, "completion_tokens": 256}})


ThreadingHTTPServer.daemon_threads = True
ThreadingHTTPServer.request_queue_size = 1024
ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), H).serve_forever()
