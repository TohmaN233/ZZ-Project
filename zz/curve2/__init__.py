"""Public, inference-only Curve2 policy. No training workspace is required."""

from __future__ import annotations

import gzip
import hashlib
import io
import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from .endgame import ValuePolicy
from .observation import Curve2Policy, DeckPrior

# Pin both the parameters and the companion files of the evaluated release.
_MANIFEST_SHA256 = "4824911d34dc76fad1d04d2e772e78cc1a4cc7675a2cd372fb15a96c2bd8bc5a"


@lru_cache(maxsize=1)
def _unpack(actor: bytes, value: bytes, priors: bytes):
    with np.load(io.BytesIO(actor), allow_pickle=False) as data:
        weights = {k: data[k] for k in ("projection", "bias", "actor", "skip")}
    with np.load(io.BytesIO(value), allow_pickle=False) as data:
        network = data["mean"], data["std"], data["w"], data["b"][0]
    for array in (*weights.values(), *network[:3]):
        array.setflags(write=False)
    training_lists = json.loads(gzip.decompress(priors))
    return weights, network, tuple(DeckPrior(rows) for rows in training_lists.values())


def load_policy(path: Path, seed: int) -> Curve2Policy:
    manifest = json.loads(path.read_bytes())
    canonical = json.dumps(manifest, sort_keys=True).encode()
    if hashlib.sha256(canonical).hexdigest() != _MANIFEST_SHA256:
        raise ValueError(f"Curve2 manifest checksum mismatch: {path}")
    blobs = {}
    for name, digest in manifest["files"].items():
        content = path.with_name(name).read_bytes()
        if hashlib.sha256(content).hexdigest() != digest:
            raise ValueError(f"Curve2 checksum mismatch: {name}")
        blobs[name] = content
    weights, network, priors = _unpack(blobs["actor.npz"], blobs["value.npz"], blobs["priors.json.gz"])
    actor = ValuePolicy(weights, seed)
    actor.configure({**manifest["options"], "value_net": network})
    return Curve2Policy(actor, priors, seed)
