"""Shared inference primitives and explicit support for legacy Curve2 checkpoints."""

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


def unpack_actor(actor: bytes):
    with np.load(io.BytesIO(actor), allow_pickle=False) as data:
        weights = {k: data[k] for k in ("projection", "bias", "actor", "skip")}
    for array in weights.values():
        array.setflags(write=False)
    return weights


@lru_cache(maxsize=2)
def unpack_model(actor: bytes, value: bytes, priors: bytes):
    weights = unpack_actor(actor)
    with np.load(io.BytesIO(value), allow_pickle=False) as data:
        network = data["mean"], data["std"], data["w"], data["b"][0]
    for array in network[:3]:
        array.setflags(write=False)
    training_lists = json.loads(gzip.decompress(priors))
    return weights, network, tuple(DeckPrior(rows) for rows in training_lists.values())


def read_bundle(path: Path, label: str, expected: str):
    """Recheck the release files on every load, even for cached parameters."""
    manifest = json.loads(path.read_bytes())
    canonical = json.dumps(manifest, sort_keys=True).encode()
    if hashlib.sha256(canonical).hexdigest() != expected:
        raise ValueError(f"{label} manifest checksum mismatch: {path}")
    blobs = {}
    for name, digest in manifest["files"].items():
        content = path.with_name(name).read_bytes()
        if hashlib.sha256(content).hexdigest() != digest:
            raise ValueError(f"{label} checksum mismatch: {name}")
        blobs[name] = content
    return manifest, blobs


def load_policy(path: Path, seed: int) -> Curve2Policy:
    manifest, blobs = read_bundle(path, "Curve2", _MANIFEST_SHA256)
    weights, network, priors = unpack_model(blobs["actor.npz"], blobs["value.npz"], blobs["priors.json.gz"])
    actor = ValuePolicy(weights, seed)
    actor.configure({**manifest["options"], "value_net": network})
    return Curve2Policy(actor, priors, seed)
