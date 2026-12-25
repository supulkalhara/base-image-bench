#!/usr/bin/env bash
# E4: the service in service.py under open-loop load. Server on CPUs 0-3, load generator on CPUs 4-7.
set -euo pipefail
cd "$(dirname "$0")"
RATES=${RATES:-25,50,100,200,300,400,600,800,1000,1400,1800}
SECONDS_PER_STEP=${SECONDS_PER_STEP:-10}
OUT=${OUT:-results/e4.jsonl}
docker network inspect benchnet >/dev/null 2>&1 || docker network create benchnet >/dev/null
: > "$OUT"
REPS=${REPS:-3}
one() {  # one LABEL IMAGE PRELOAD_KEY PYTHON [env...]
  local label=$1 img=$2 pre=$3 py=$4; shift 4
  local envs=(); for e in "$@"; do envs+=(-e "$e"); done
  docker rm -f svc >/dev/null 2>&1 || true
  docker run -d --rm --name svc --network benchnet --cpuset-cpus 0-3 --memory 4g -v "$PWD":/bench ${envs[@]+"${envs[@]}"} "bench:$img" \
    sh -c ". /etc/bench-allocators; export LD_PRELOAD=\${$pre:-}; exec $py service.py" >/dev/null
  docker run --rm --network benchnet --cpuset-cpus 4-7 -v "$PWD":/bench bench:glibc \
    /pbs-ft/bin/python loadgen.py svc:8080 --rates "$RATES" --seconds "$SECONDS_PER_STEP" --conns 64 --label "$label" --rep "$rep" >> "$OUT"
  docker rm -f svc >/dev/null
}
for rep in $(seq 1 "$REPS"); do
  one musl                  musl  none     python
  one musl+jemalloc         musl  jemalloc python
  one glibc                 glibc none     python
  one glibc+protobuf-python glibc none     python PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python
  one musl-ft               musl  none     /pbs-ft/bin/python
  one glibc-ft              glibc none     /pbs-ft/bin/python
done
echo done
