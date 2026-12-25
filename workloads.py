"""Multithreaded workloads typical of an LLM-facing Python service. Prints one JSON line per run.

usage: python workloads.py WORKLOAD --threads 1,2,4,8 --reps 5 --label NAME [--ops N]
workloads:
  tokenize  - Hugging Face tokenizers, encode_batch of one 10 KiB prompt (native code, GIL released)
  tiktoken  - tiktoken encode_ordinary of one 10 KiB prompt, same vocabulary (native code, GIL released)
  pyjson    - pure-Python request handling: build, dump and parse a chat request (GIL held unless free-threaded)
  otlp      - encode 64 LLM spans with prompt content to OTLP protobuf (what a trace exporter does per batch)
"""
import argparse, json, os, platform, sys, sysconfig, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
CORPUS = open(os.path.join(HERE, "corpus.txt"), encoding="utf-8").read()
PROMPTS = [CORPUS[i:i + 10240] for i in range(0, 10240 * 256, 10240)]


def libc():
    name, ver = platform.libc_ver()
    if name and name != "musl":  # 3.14 reports musl with a truncated version ("1")
        return f"{name} {ver}"
    try:  # musl: platform.libc_ver() is empty
        import subprocess
        out = subprocess.run(["ldd", "--version"], capture_output=True, text=True)
        txt = (out.stdout + out.stderr).splitlines()
        return " ".join(t.strip() for t in txt[:2] if t.strip()) or "unknown"
    except Exception:
        return "unknown"


def make_tokenize():
    os.environ.setdefault("RAYON_NUM_THREADS", "1")
    from tokenizers import Tokenizer
    tok = Tokenizer.from_file(os.path.join(HERE, "tokenizer.json"))

    def op(i):  # encode() keeps the GIL; encode_batch() releases it, as a service's token counter should
        return len(tok.encode_batch([PROMPTS[i % len(PROMPTS)]])[0].ids)
    return op, {"tokenizers": __import__("tokenizers").__version__}


def bytes_to_unicode():
    bs = list(range(ord("!"), ord("~") + 1)) + list(range(ord("\xa1"), ord("\xac") + 1)) + list(range(ord("\xae"), ord("\xff") + 1))
    cs, n = bs[:], 0
    for b in range(256):
        if b not in bs:
            bs.append(b); cs.append(256 + n); n += 1
    return dict(zip(bs, map(chr, cs)))


def make_tiktoken():
    import tiktoken
    u2b = {v: k for k, v in bytes_to_unicode().items()}
    vocab = json.load(open(os.path.join(HERE, "tokenizer.json")))["model"]["vocab"]
    ranks = {bytes(u2b[c] for c in t): i for t, i in vocab.items()}
    enc = tiktoken.Encoding("bench", pat_str=r"""'(?:[sdmt]|ll|ve|re)| ?\p{L}+| ?\p{N}+| ?[^\s\p{L}\p{N}]+|\s+(?!\S)|\s+""",
                            mergeable_ranks=ranks, special_tokens={})

    def op(i):
        return len(enc.encode_ordinary(PROMPTS[i % len(PROMPTS)]))
    return op, {"tiktoken": tiktoken.__version__}


def make_pyjson():
    def op(i):
        p = PROMPTS[i % len(PROMPTS)]
        req = {"model": "m", "stream": False, "metadata": {"user": f"u{i}", "tags": ["a", "b"]},
               "messages": [{"role": "system", "content": p[:2048]},
                            {"role": "user", "content": p},
                            {"role": "assistant", "content": p[::-1][:4096]}]}
        body = json.dumps(req)
        back = json.loads(body)
        words = sum(len(m["content"].split()) for m in back["messages"])
        resp = {"id": f"r{i}", "choices": [{"message": {"role": "assistant", "content": " ".join(back["messages"][1]["content"].split()[:200])}}],
                "usage": {"prompt_tokens": words, "completion_tokens": 200}}
        return len(json.dumps(resp))
    return op, {}


def make_otlp():
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult
    from opentelemetry.exporter.otlp.proto.common.trace_encoder import encode_spans
    from google.protobuf.internal import api_implementation

    class Keep(SpanExporter):
        spans = []

        def export(self, s):
            self.spans.extend(s)
            return SpanExportResult.SUCCESS

    keep = Keep()
    tp = TracerProvider()
    tp.add_span_processor(SimpleSpanProcessor(keep))
    tracer = tp.get_tracer("bench")
    for j in range(64):
        with tracer.start_as_current_span("chat m") as sp:
            sp.set_attributes({"gen_ai.operation.name": "chat", "gen_ai.request.model": "m",
                               "gen_ai.usage.input_tokens": 2753, "gen_ai.usage.output_tokens": 512,
                               "gen_ai.prompt": PROMPTS[j], "gen_ai.completion": PROMPTS[j + 64][:2048]})
    batch = list(keep.spans)

    def op(i):
        return len(encode_spans(batch).SerializeToString())
    return op, {"protobuf": api_implementation.Type(), "protobuf_version": __import__("google.protobuf").protobuf.__version__}


def run(op, threads, ops):
    per = [ops // threads + (1 if t < ops % threads else 0) for t in range(threads)]
    barrier = threading.Barrier(threads + 1)

    def worker(t):
        barrier.wait()
        base = t * 100_003
        for k in range(per[t]):
            op(base + k)

    ts = [threading.Thread(target=worker, args=(t,)) for t in range(threads)]
    for t in ts:
        t.start()
    c0 = time.process_time()
    barrier.wait()
    w0 = time.perf_counter()
    for t in ts:
        t.join()
    return time.perf_counter() - w0, time.process_time() - c0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("workload", choices=["tokenize", "tiktoken", "pyjson", "otlp"])
    ap.add_argument("--threads", default="1,2,4,8")
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--ops", type=int, default=0)
    ap.add_argument("--label", required=True)
    a = ap.parse_args()
    op, versions = {"tokenize": make_tokenize, "tiktoken": make_tiktoken, "pyjson": make_pyjson, "otlp": make_otlp}[a.workload]()
    ops = a.ops or {"tokenize": 2400, "tiktoken": 4000, "pyjson": 4000, "otlp": 120}[a.workload]
    gil = getattr(sys, "_is_gil_enabled", lambda: True)()
    meta = {"label": a.label, "workload": a.workload, "python": platform.python_version(),
            "free_threaded": bool(sysconfig.get_config_var("Py_GIL_DISABLED")), "gil_enabled": gil,
            "libc": libc(), "ld_preload": os.environ.get("LD_PRELOAD", ""), "machine": platform.machine(),
            "cpus": os.cpu_count(), **versions}
    run(op, 1, max(ops // 20, 5))  # warm-up
    for rep in range(a.reps):
        for t in [int(x) for x in a.threads.split(",")]:
            wall, cpu = run(op, t, ops)
            print(json.dumps({**meta, "threads": t, "rep": rep, "ops": ops, "wall_s": round(wall, 4),
                              "cpu_s": round(cpu, 4), "ops_per_s": round(ops / wall, 2)}), flush=True)


if __name__ == "__main__":
    main()
