"""Public High difficulty. Select the evaluated actor from the owner's starting list."""

from __future__ import annotations

import hashlib
import io
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from zz.curve2 import read_bundle, unpack_actor, unpack_model
from zz.curve2.observation import VisibleSeatPolicy

from . import features, trace
from .combo import Search
from .combo_value import load_gate, load_value
from .ex03 import EX03Actor
from .trace import TraceActor

_MANIFEST_SHA256 = "3cef1c8e3ad39064130c38d2e4509f73db28273a6fdd5dc0f218de9fb7001be1"
_CONTINUATION_SHA256 = "95ba84f5d0c339c629400bac7f5498efc6412d7649b1c3562a65f283e2a2ea25"
_GATE_SHA256 = "99165e716c01d8cd4f9ffd89f63dd695e50d5a5270dd63394db0790b6364dc49"


@lru_cache(maxsize=1)
def _unpack_search(continuation: bytes, gate: bytes) -> Search:
    # Keep the original High checkpoint intact. Cache by contents so a changed
    # or missing companion cannot silently reuse the previous session's head.
    if hashlib.sha256(continuation).hexdigest() != _CONTINUATION_SHA256:
        raise ValueError("High checksum mismatch: continuation.npz")
    if hashlib.sha256(gate).hexdigest() != _GATE_SHA256:
        raise ValueError("High checksum mismatch: gate.npz")
    return Search(
        value=load_value(io.BytesIO(continuation)),
        margin=0.03,
        gate=load_gate(io.BytesIO(gate)),
        threshold=0.0,
    )


@dataclass(frozen=True)
class _Parameters:
    general: dict
    specialist: dict
    options: dict
    priors: tuple
    head: dict
    preferences: dict
    attributes: dict


@lru_cache(maxsize=1)
def _unpack(manifest_bytes, actor, general, value, priors, attributes):
    manifest = json.loads(manifest_bytes)
    head = manifest["trace"]
    preferences = manifest["ex03"]
    if (
        tuple(head["input"]) != trace.NAMES
        or tuple(head["target_input"]) != trace.TARGETS
        or tuple(preferences["cols"]) != features.NAMES
    ):
        raise ValueError("High policy feature order does not match the model")
    weights, network, decks = unpack_model(general, value, priors)
    return _Parameters(
        weights,
        unpack_actor(actor),
        {**manifest["options"], "value_net": network},
        decks,
        head,
        preferences,
        json.loads(attributes),
    )


class HighPolicy(VisibleSeatPolicy):
    def __init__(self, params: _Parameters, seed: int, combo=None):
        self._params = params
        self.combo = combo
        self.mode = "trace"
        super().__init__(TraceActor(params.general, seed, params.options, params.head), params.priors, seed)
        self.policy.combo = combo

    def for_seed(self, seed):
        return HighPolicy(self._params, seed, self.combo)

    def bind_deck(self, seat, recipe, forces):
        if self.seat == seat:
            return
        # This is the same split used by the approved preview. Neither the opponent's
        # list nor cards acquired during the game may change the selected actor.
        packs = {key.split("_")[-2].upper() for key, count in recipe.items() if count > 0 and "_" in key}
        specialist = "EX03" in packs and packs.isdisjoint({"EX04", "EX04C"})
        params = self._params
        if specialist:
            self.policy = EX03Actor(
                params.specialist,
                self.seed,
                params.options,
                params.head,
                params.preferences,
                params.attributes,
            )
        elif self.seat is not None:
            self.policy = TraceActor(params.general, self.seed, params.options, params.head)
        self.mode = "ex03" if specialist else "trace"
        self.policy.combo = self.combo
        super().bind_deck(seat, recipe, forces)


def load_policy(path: Path, seed: int) -> HighPolicy:
    manifest, blobs = read_bundle(path, "High", _MANIFEST_SHA256)
    params = _unpack(
        json.dumps(manifest, sort_keys=True).encode(),
        blobs["actor.npz"],
        blobs["general.npz"],
        blobs["value.npz"],
        blobs["priors.json.gz"],
        blobs["attrs.json"],
    )
    search = _unpack_search(
        path.with_name("continuation.npz").read_bytes(),
        path.with_name("gate.npz").read_bytes(),
    )
    return HighPolicy(params, seed, search)
