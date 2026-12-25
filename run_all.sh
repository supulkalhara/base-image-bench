#!/usr/bin/env bash
# Runs every experiment in the paper. Results go to results/*.jsonl, one JSON object per measurement.
# Needs Docker and the two images: docker build -t bench:musl --build-arg BASE=python:3.14-alpine .
#                                  docker build -t bench:glibc --build-arg BASE=python:3.14-slim .
set -euo pipefail
cd "$(dirname "$0")"
REPS=${REPS:-5}
THREADS=${THREADS:-1,2,4,8}
CPUS=${CPUS:-0-7}
mkdir -p results
ops() { case $1 in tokenize) echo 1600;; tiktoken) echo 6000;; pyjson) echo 15000;; otlp) echo 400;; esac; }

run() {  # run IMAGE LABEL PYTHON PRELOAD_KEY WORKLOAD OUTFILE [extra docker args...]
  local img=$1 label=$2 py=$3 pre=$4 w=$5 out=$6; shift 6
  docker run --rm --cpuset-cpus "$CPUS" --memory 6g "$@" "bench:$img" sh -c \
    ". /etc/bench-allocators; export LD_PRELOAD=\${$pre:-}; exec $py workloads.py $w --threads $THREADS --reps $REPS --ops $(ops $w) --label $label" \
    >> "$out"
}

if [[ " ${*:-e1 e2 e3} " == *" e1 "* ]]; then
  # E1: allocator x workload on the images' own CPython 3.14 (GIL build)
  : > results/e1.jsonl
  for w in tokenize tiktoken pyjson otlp; do
    run musl  musl                 python none            $w results/e1.jsonl
    run musl  musl+jemalloc        python jemalloc        $w results/e1.jsonl
    run musl  musl+mimalloc        python mimalloc        $w results/e1.jsonl
    run musl  musl+mimalloc-secure python mimalloc_secure $w results/e1.jsonl
    run glibc glibc                python none            $w results/e1.jsonl
    run glibc glibc+jemalloc       python jemalloc        $w results/e1.jsonl
    run glibc glibc+mimalloc       python mimalloc        $w results/e1.jsonl
  done
  run glibc glibc+protobuf-python python none otlp results/e1.jsonl -e PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python
fi

if [[ " ${*:-e1 e2 e3} " == *" e2 "* ]]; then
  # E2: GIL vs free-threaded builds (python-build-standalone 3.14.11), musl vs glibc
  : > results/e2.jsonl
  for w in tokenize tiktoken pyjson; do
    for img in musl glibc; do
      run $img $img-gil       /pbs-gil/bin/python none     $w results/e2.jsonl
      run $img $img-ft        /pbs-ft/bin/python  none     $w results/e2.jsonl
      run $img $img-ft+mimalloc /pbs-ft/bin/python mimalloc $w results/e2.jsonl
    done
  done
fi

if [[ " ${*:-e1 e2 e3} " == *" e3 "* ]]; then
  # E3: system calls behind the musl result (tokenize, 8 threads, one run each)
  : > results/e3.txt
  for cfg in "musl none" "musl jemalloc" "glibc none"; do
    set -- $cfg
    echo "=== $1 ${2}" >> results/e3.txt
    docker run --rm --cpuset-cpus "$CPUS" --cap-add SYS_PTRACE "bench:$1" sh -c \
      ". /etc/bench-allocators; export LD_PRELOAD=\${$2:-}; strace -f -c -o /tmp/s.txt python workloads.py tokenize --threads 8 --reps 1 --ops 800 --label x >/dev/null; head -25 /tmp/s.txt" \
      >> results/e3.txt
  done
fi
echo done
