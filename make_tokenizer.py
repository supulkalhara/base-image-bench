"""Build a deterministic corpus from CPython's own standard library and train a byte-level BPE tokenizer on it.
Run once; the outputs (corpus.txt, tokenizer.json) are copied into every image so all runs share them."""
import pathlib, sysconfig
from tokenizers import Tokenizer, models, pre_tokenizers, decoders, trainers

root = pathlib.Path(sysconfig.get_paths()["stdlib"])
files = sorted(p for p in root.rglob("*.py") if "test" not in p.parts and "idlelib" not in p.parts)
parts, size = [], 0
for p in files:
    t = p.read_text(encoding="utf-8", errors="replace")
    parts.append(t); size += len(t)
    if size >= 8_000_000:
        break
corpus = "".join(parts)[:8_000_000]
pathlib.Path("corpus.txt").write_text(corpus, encoding="utf-8")

tok = Tokenizer(models.BPE())
tok.pre_tokenizer = pre_tokenizers.ByteLevel(add_prefix_space=False)
tok.decoder = decoders.ByteLevel()
trainer = trainers.BpeTrainer(vocab_size=32000, initial_alphabet=pre_tokenizers.ByteLevel.alphabet(), show_progress=False)
tok.train_from_iterator([corpus[i:i + 100_000] for i in range(0, len(corpus), 100_000)], trainer)
tok.save("tokenizer.json")
print(f"corpus {len(corpus)} chars from {len(parts)} files; vocab {tok.get_vocab_size()}; "
      f"10 KiB sample -> {len(tok.encode(corpus[:10240]).ids)} tokens")
