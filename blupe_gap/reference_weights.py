"""Prepare and verify the selected checkpoints in a dedicated Hugging Face cache."""

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile


@dataclass(frozen=True)
class Checkpoint:
    model: str
    revision: str
    weight: str
    sha256: str
    files: tuple[str, ...]

    def cache_repo(self, cache: Path) -> Path:
        return cache / ("models--" + self.model.replace("/", "--"))

    def snapshot(self, cache: Path) -> Path:
        return self.cache_repo(cache) / "snapshots" / self.revision

    def verify(self, cache: Path) -> None:
        snapshot = self.snapshot(cache)
        for filename in self.files:
            if not (snapshot / filename).is_file():
                raise ValueError(f"Missing {filename} for {self.model}@{self.revision}. "
                                 "Run tools/prepare-reference.sh.")
        with (snapshot / self.weight).open("rb") as source:
            digest = hashlib.file_digest(source, "sha256").hexdigest()
        if digest != self.sha256:
            raise ValueError(f"Checkpoint checksum did not match {self.model}@{self.revision}")


DINO = Checkpoint(
    "IDEA-Research/grounding-dino-base", "12bdfa3120f3e7ec7b434d90674b3396eccf88eb",
    "model.safetensors", "5548f844c928c4b6f411fa8cbcc2bfa8dbbba437cb1d513975519f93c2a9ed21",
    ("config.json", "model.safetensors", "preprocessor_config.json", "special_tokens_map.json",
     "tokenizer.json", "tokenizer_config.json", "vocab.txt"),
)
SAM3 = Checkpoint(
    "facebook/sam3", "3c879f39826c281e95690f02c7821c4de09afae7",
    "sam3.pt", "9999e2341ceef5e136daa386eecb55cb414446a00ac2b55eb2dfd2f7c3cf8c9e",
    ("config.json", "sam3.pt"),
)


def checkpoint_revisions() -> dict[str, str]:
    return {checkpoint.model: checkpoint.revision for checkpoint in (DINO, SAM3)}


def prepare(cache: Path) -> None:
    from huggingface_hub import snapshot_download

    for checkpoint in (DINO, SAM3):
        snapshot = checkpoint.snapshot(cache)
        if not all((snapshot / filename).is_file() for filename in checkpoint.files):
            snapshot_download(repo_id=checkpoint.model, revision=checkpoint.revision,
                              allow_patterns=checkpoint.files, cache_dir=cache)
        checkpoint.verify(cache)

    # The pinned SAM3 package calls hf_hub_download without a revision. Its
    # offline worker resolves "main" through this dedicated cache's local ref.
    ref = SAM3.cache_repo(cache) / "refs" / "main"
    ref.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=ref.parent, mode="w", encoding="ascii", delete=False) as pending:
        pending.write(SAM3.revision)
    Path(pending.name).replace(ref)


def worker_environment(cache: Path, *, dino: Checkpoint = DINO,
                       sam3: Checkpoint = SAM3) -> dict[str, str]:
    cache = cache.resolve()
    ref = sam3.cache_repo(cache) / "refs" / "main"
    if not ref.is_file() or ref.read_text(encoding="ascii") != sam3.revision:
        raise ValueError("The SAM3 cache does not resolve to the selected checkpoint. "
                         "Run tools/prepare-reference.sh.")
    for checkpoint in (dino, sam3):
        checkpoint.verify(cache)
    return {
        "HF_HUB_CACHE": str(cache),
        "HF_HUB_OFFLINE": "1",
        "GAP_DINO_MODEL": str(dino.snapshot(cache)),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path, help="Dedicated checkpoint cache for this deployment")
    args = parser.parse_args()
    try:
        prepare(args.cache.resolve())
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(checkpoint_revisions()))


if __name__ == "__main__":
    main()
