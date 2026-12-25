"""Which binary wheels do popular LLM-service packages publish? Reads PyPI's JSON API."""
import json, sys, urllib.request

PKGS = ["tokenizers", "tiktoken", "protobuf", "grpcio", "orjson", "pydantic-core", "numpy", "uvloop",
        "httptools", "cryptography", "aiohttp", "regex", "safetensors", "sentencepiece", "zstandard",
        "msgpack", "pyyaml", "markupsafe", "ujson", "xxhash"]

def tags(fn):
    return fn[:-4].split("-")[-3:]  # python, abi, platform

rows = []
for p in PKGS:
    d = json.load(urllib.request.urlopen(urllib.request.Request(f"https://pypi.org/pypi/{p}/json", headers={"User-Agent": "wheel-survey/1.0"}), timeout=30))
    v = d["info"]["version"]
    files = [f["filename"] for f in d["urls"] if f["filename"].endswith(".whl")]
    def has(pred):
        return any(pred(*tags(f)) for f in files)
    plat = lambda s: (lambda py, abi, pl: s in pl)
    row = {
        "package": p, "version": v,
        "manylinux_x86_64": has(lambda py, abi, pl: "manylinux" in pl and "x86_64" in pl),
        "manylinux_aarch64": has(lambda py, abi, pl: "manylinux" in pl and "aarch64" in pl),
        "musllinux_x86_64": has(lambda py, abi, pl: "musllinux" in pl and "x86_64" in pl),
        "musllinux_aarch64": has(lambda py, abi, pl: "musllinux" in pl and "aarch64" in pl),
        "pure_python": has(lambda py, abi, pl: pl == "any"),
        "cp314t": has(lambda py, abi, pl: abi == "cp314t"),
        "abi3": has(lambda py, abi, pl: abi == "abi3"),
    }
    rows.append(row)
json.dump(rows, open(sys.argv[1] if len(sys.argv) > 1 else "results/wheel_survey.json", "w"), indent=1)
cols = list(rows[0])
print("\t".join(cols))
for r in rows:
    print("\t".join(str(r[c]) for c in cols))
