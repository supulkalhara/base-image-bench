ARG BASE=python:3.14-slim
FROM ${BASE}
ENV PIP_ROOT_USER_ACTION=ignore PIP_DISABLE_PIP_VERSION_CHECK=1 UV_PYTHON_INSTALL_DIR=/opt/uvpy RAYON_NUM_THREADS=1
RUN if command -v apk >/dev/null; then apk add --no-cache jemalloc mimalloc3 mimalloc3-insecure strace; \
    else apt-get update && apt-get install -y --no-install-recommends libjemalloc2 libmimalloc3 strace && rm -rf /var/lib/apt/lists/*; fi \
 && f() { find / -name "$1" -not -path '/proc/*' 2>/dev/null | sort | head -1; } \
 && { echo "jemalloc=$(f 'libjemalloc.so.2')"; \
      if command -v apk >/dev/null; then echo "mimalloc=$(f 'libmimalloc-insecure.so.3')"; echo "mimalloc_secure=$(f 'libmimalloc-secure.so.3')"; \
      else echo "mimalloc=$(f 'libmimalloc.so.3')"; fi; } > /etc/bench-allocators \
 && cat /etc/bench-allocators
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --only-binary=:all: -r /tmp/requirements.txt uv==0.14.0
# python-build-standalone 3.14.11 builds, with and without the GIL, for the free-threading comparison
RUN uv python install 3.14.11 3.14.11+freethreaded \
 && uv venv -q --python 3.14.11 /pbs-gil && uv venv -q --python 3.14.11+freethreaded /pbs-ft \
 && for v in /pbs-gil /pbs-ft; do uv pip install -q --python $v/bin/python --only-binary=:all: -r /tmp/requirements.txt; done
WORKDIR /bench
COPY corpus.txt tokenizer.json *.py ./
