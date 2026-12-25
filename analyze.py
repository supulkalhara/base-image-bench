"""Summarise results/*.jsonl: median and range over repetitions, written as CSV and as pgfplots tables."""
import collections, csv, json, pathlib, statistics, sys

R = pathlib.Path(__file__).with_name("results")


def load(name):
    p = R / name
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.exists() else []


def summarise(rows, key="ops_per_s"):
    g = collections.defaultdict(list)
    for r in rows:
        g[(r["workload"], r["label"], r["threads"])].append(r[key])
    out = []
    for (w, l, t), v in sorted(g.items()):
        out.append({"workload": w, "label": l, "threads": t, "n": len(v), "median": statistics.median(v),
                    "min": min(v), "max": max(v)})
    return out


def write(name, s):
    # If there is no data, skip CSV creation and return an empty mapping.
    if not s:
        return {}
    with open(R / f"{name}_summary.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(s[0]))
        w.writeheader()
        w.writerows(s)
    # one pgfplots table per workload: threads, then median/min/max per label
    by_w = collections.defaultdict(lambda: collections.defaultdict(dict))
    for r in s:
        by_w[r["workload"]][r["label"]][r["threads"]] = r
    for w, labels in by_w.items():
        threads = sorted({t for d in labels.values() for t in d})
        cols = ["threads"] + [f"{l}{suf}".replace("+", "_").replace("-", "_") for l in labels for suf in ("", "_lo", "_hi")]
        lines = [" ".join(cols)]
        for t in threads:
            row = [str(t)]
            for l, d in labels.items():
                x = d.get(t)
                row += [f"{x['median']:.1f}", f"{x['median'] - x['min']:.1f}", f"{x['max'] - x['median']:.1f}"] if x else ["nan"] * 3
            lines.append(" ".join(row))
        (R / f"{name}_{w}.dat").write_text("\n".join(lines) + "\n")
    return by_w


def show(by_w):
    for w, labels in by_w.items():
        print(f"\n## {w}")
        for l, d in labels.items():
            ts = sorted(d)
            base = d[ts[0]]["median"]
            cells = "  ".join(f"T{t}={d[t]['median']:.0f} [{d[t]['min']:.0f}-{d[t]['max']:.0f}]" for t in ts)
            print(f"{l:24s} {cells}   x{d[ts[-1]]['median'] / base:.2f} at T{ts[-1]}")


if __name__ == "__main__":
    for name in sys.argv[1:] or ["e1", "e2"]:
        rows = load(f"{name}.jsonl")
        if rows:
            print(f"# {name}: {len(rows)} measurements")
            show(write(name, summarise(rows)))


def service(rows, slo_ms=1000):
    """E4: per configuration, the highest offered rate sustained (throughput >= 95% of offered, p99 <= slo_ms),
    median over repetitions, plus median latency and CPU per request at each rate."""
    g = collections.defaultdict(list)
    for r in rows:
        g[(r["label"], r["offered_rps"])].append(r)
    cap = collections.defaultdict(dict)
    for r in rows:
        ok = r["throughput_rps"] >= 0.95 * r["offered_rps"] and r["p99_ms"] is not None and r["p99_ms"] <= slo_ms
        cap[r["label"]].setdefault(r["rep"], 0)
        if ok:
            cap[r["label"]][r["rep"]] = max(cap[r["label"]][r["rep"]], r["offered_rps"])
    med = lambda v: statistics.median(v) if v else None
    out = []
    for (l, o), v in sorted(g.items()):
        out.append({"label": l, "offered": o, "n": len(v), "throughput": med([x["throughput_rps"] for x in v]),
                    "p50": med([x["p50_ms"] for x in v if x["p50_ms"] is not None]),
                    "p99": med([x["p99_ms"] for x in v if x["p99_ms"] is not None]),
                    "cpu_ms": med([x["server_cpu_ms_per_req"] for x in v if x["server_cpu_ms_per_req"]])})
    with open(R / "e4_summary.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0])); w.writeheader(); w.writerows(out)
    labels = sorted({r["label"] for r in out})
    rates = sorted({r["offered"] for r in out})
    look = {(r["label"], r["offered"]): r for r in out}
    for metric in ("p99", "throughput"):  # medians only where every repetition reached this rate
        lines = ["offered " + " ".join(l.replace("+", "_").replace("-", "_") for l in labels)]
        for o in rates:
            lines.append(f"{o:g} " + " ".join(f"{look[(l, o)][metric]:.1f}" if (l, o) in look and look[(l, o)]["n"] == len(cap[l]) else "nan" for l in labels))
        (R / f"e4_{metric}.dat").write_text("\n".join(lines) + "\n")
    print(f"\n# e4: capacity at p99 <= {slo_ms} ms (median of reps) and CPU ms/request at 100 rps")
    for l in labels:
        c = sorted(cap[l].values())
        print(f"{l:24s} capacity {statistics.median(c):g} rps {c}   cpu@100 {look.get((l, 100.0), {}).get('cpu_ms')}")
    return out


if __name__ == "__main__" and (R / "e4.jsonl").exists():
    service(load("e4.jsonl"))
