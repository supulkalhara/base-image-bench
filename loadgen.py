"""Open-loop load generator: sends at fixed rates whatever the server does, and measures latency from each
request's scheduled send time, so queueing delay is counted (no coordinated omission).

usage: python loadgen.py HOST:PORT --rates 50,100,200 --seconds 10 --conns 64 --label NAME"""
import argparse, http.client, json, os, queue, statistics, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
CORPUS = open(os.path.join(HERE, "corpus.txt"), encoding="utf-8").read()
BODIES = [json.dumps({"model": "m", "messages": [{"role": "user", "content": CORPUS[i:i + 10240]}]}).encode()
          for i in range(0, 10240 * 64, 10240)]


def stats(host, port):
    c = http.client.HTTPConnection(host, port, timeout=10)
    c.request("GET", "/stats")
    d = json.loads(c.getresponse().read())
    c.close()
    return d


def step(host, port, rate, seconds, conns, timeout):
    q, lat, errors, lk = queue.Queue(), [], [0], threading.Lock()

    def worker():
        c = None
        while True:
            item = q.get()
            if item is None:
                return
            sched, body = item
            if time.perf_counter() - sched > timeout:  # waited past the client timeout in our own queue: count as failed
                with lk:
                    errors[0] += 1
                continue
            try:
                if c is None:
                    c = http.client.HTTPConnection(host, port, timeout=timeout)
                c.request("POST", "/v1/chat/completions", body, {"Content-Type": "application/json"})
                r = c.getresponse()
                r.read()
                ok = r.status == 200
            except Exception:
                ok = False
                c = None
            done = time.perf_counter()
            with lk:
                if ok:
                    lat.append(done - sched)
                else:
                    errors[0] += 1

    ws = [threading.Thread(target=worker, daemon=True) for _ in range(conns)]
    for w in ws:
        w.start()
    s0 = stats(host, port)
    n = int(rate * seconds)
    t0 = time.perf_counter() + 0.05
    for i in range(n):
        sched = t0 + i / rate
        d = sched - time.perf_counter()
        if d > 0:
            time.sleep(d)
        q.put((sched, BODIES[i % len(BODIES)]))
    for _ in ws:
        q.put(None)
    for w in ws:
        w.join(timeout + seconds)
    elapsed = time.perf_counter() - t0
    s1 = stats(host, port)
    lat.sort()
    pct = lambda p: round(lat[min(len(lat) - 1, int(p * len(lat)))] * 1000, 1) if lat else None
    done = s1["requests"] - s0["requests"]
    return {"offered_rps": rate, "sent": n, "ok": len(lat), "errors": errors[0], "elapsed_s": round(elapsed, 2),
            "throughput_rps": round(len(lat) / elapsed, 1), "p50_ms": pct(0.50), "p95_ms": pct(0.95), "p99_ms": pct(0.99),
            "server_cpu_ms_per_req": round((s1["cpu"] - s0["cpu"]) * 1000 / done, 3) if done else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("target")
    ap.add_argument("--rates", default="50,100,200,400")
    ap.add_argument("--seconds", type=float, default=10)
    ap.add_argument("--conns", type=int, default=64)
    ap.add_argument("--timeout", type=float, default=30)
    ap.add_argument("--label", required=True)
    ap.add_argument("--rep", type=int, default=1)
    a = ap.parse_args()
    host, port = a.target.split(":")
    for _ in range(50):
        try:
            stats(host, int(port)); break
        except Exception:
            time.sleep(0.2)
    for r in [float(x) for x in a.rates.split(",")]:
        res = step(host, int(port), r, a.seconds, a.conns, a.timeout)
        print(json.dumps({"label": a.label, "rep": a.rep, **res}), flush=True)
        if res["throughput_rps"] < 0.7 * r:  # saturated: higher rates only add queueing
            break
        time.sleep(2)


if __name__ == "__main__":
    main()
