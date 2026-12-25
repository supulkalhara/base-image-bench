# Base-image benchmark: musl vs glibc, allocators, free-threaded CPython 3.14

The benchmark behind the paper "The Base Image Is a Performance Decision". It needs Docker and runs the same work on
`python:3.14-alpine` (musl) and `python:3.14-slim` (glibc).

```bash
docker build -t bench:musl  --build-arg BASE=python:3.14-alpine .
docker build -t bench:glibc --build-arg BASE=python:3.14-slim .
bash run_all.sh e1 e2 e3      # microbenchmarks, free-threaded comparison, strace counts (about 40 min)
bash run_service.sh           # service under open-loop load (about 30 min)
python3 analyze.py e1 e2      # medians and ranges, plus the .dat tables the paper plots
python3 wheel_survey.py       # wheel availability on PyPI today
```

`run_all.sh` pins the containers to CPUs 0-7 (`CPUS=` to change). `run_service.sh` puts the server on CPUs 0-3 and the
load generator on 4-7. `corpus.txt` and `tokenizer.json` were made by `make_tokenizer.py` from the CPython 3.14 standard library. `corpus.txt` is not shipped: it is CPython's own source, which keeps its licence. `python3 make_tokenizer.py` rebuilds both from the standard library of the Python you run it with; `tokenizer.json`, the vocabulary the published runs used, is shipped so the numbers can be reproduced without it.

| File | What it is |
|---|---|
| `workloads.py` | tokenize, tiktoken, pyjson, otlp workloads; one JSON line per run |
| `service.py`, `loadgen.py` | the HTTP service and the open-loop load generator |
| `results/` | raw JSON lines from the paper's runs, `e3.txt` strace output, `wheel_survey.json` |

The shipped results were recorded on an arm64 Linux VM (Colima, 8 vCPUs) on an Apple M4. Their `libc` field reads
`musl 1` because of how Python 3.14 reports musl. The real version was 1.2.6, and `workloads.py` now records it in full.
