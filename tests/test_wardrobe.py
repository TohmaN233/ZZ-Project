"""Costumes are optional presentation data, scoped to a character and player."""
import json
from pathlib import Path

import pytest

from zz.deckcode0 import (
    DECKCODE0_GREEN_FORCES, DECKCODE0_YELLOW_FORCES,
    DEMETE_GREEN_RECIPE, KANATANA_YELLOW_RECIPE,
)
from zz.multiplayer.client import MultiplayerClientStore
from zz.multiplayer.protocol import PROTOCOL_VERSION, ProtocolError, serialize_client_message
from zz.multiplayer.service import MultiplayerServer
from zz.multiplayer.transport import InMemoryTransport
from zz.web.profiles import WARDROBE, normalize_profile
from zz.web.settings_store import SettingsStore


def test_outfits_round_trip_independently(tmp_path):
    settings = SettingsStore(tmp_path)
    assert settings.load()["playerProfile"] == {"codemanId": None, "playmatId": None}
    alice = {"codemanId": "codeman_09_charlotte_seems", "outfitId": "Dete300", "playmatId": "mat"}
    bob = {**alice, "outfitId": "Dete200"}
    settings.save({"playerProfile": alice, "opponentProfile": bob})
    assert settings.load()["playerProfile"] == alice
    assert settings.load()["opponentProfile"] == bob
    settings.save({"playerProfile": {**alice, "codemanId": "codeman_02_eilietta_lash"}})
    assert "outfitId" not in settings.load()["playerProfile"]
    assert settings.load()["opponentProfile"] == bob
    assert normalize_profile({"outfitId": "Asun000"})["codemanId"] is None


@pytest.mark.parametrize("bad", ["../../Dete000", "Neet400", "Dete666", {}, 0, None])
def test_network_rejects_invalid_or_cross_character_looks(bad):
    profile = {"codemanId": "codeman_09_charlotte_seems", "outfitId": bad}
    with pytest.raises(ProtocolError):
        serialize_client_message({
            "messageId": "m", "protocolVersion": PROTOCOL_VERSION, "type": "SELECT_DECK",
            "payload": {"deck": {"CARD_001": 1}, "forces": ["F01", "F02"], "profile": profile},
        })


def test_profile_tracks_owner_across_opposite_seats():
    server = MultiplayerServer(room_code_factory=lambda: "ZZ0001", seed_factory=lambda: 701)
    alice, bob = (MultiplayerClientStore(InMemoryTransport(server, key)) for key in ("alice", "bob"))
    alice.connect()
    bob.connect()
    alice.create_room(display_name="Alice")
    bob.join_room("ZZ0001", display_name="Bob")
    for client, deck, forces, outfit in [
        (alice, KANATANA_YELLOW_RECIPE, DECKCODE0_YELLOW_FORCES, "Dete200"),
        (bob, DEMETE_GREEN_RECIPE, DECKCODE0_GREEN_FORCES, "Dete300"),
    ]:
        client._send("SELECT_DECK", {"deck": dict(deck), "forces": list(forces),
                     "profile": {"codemanId": "codeman_09_charlotte_seems", "outfitId": outfit}})
    alice.set_ready(True)
    bob.set_ready(True)
    alice.select_opening_choice("scissors")
    bob.select_opening_choice("rock")
    for client, looks in [(alice, ["Dete200", "Dete300"]), (bob, ["Dete300", "Dete200"])]:
        players = client.gameplay_view["players"]
        assert [players[k]["profile"]["outfitId"] for k in ("human", "opponent")] == looks


@pytest.mark.parametrize("owner", WARDROBE)
def test_equipped_models_have_motion_face_and_portrait(owner):
    root = Path(__file__).resolve().parents[1] / "zz/web/static/duel3d"
    for model, (eye, crown) in WARDROBE[owner].items():
        assert 1 < eye < crown < 2.5
        profile = {"codemanId": owner, "outfitId": model}
        assert normalize_profile(profile)["outfitId"] == model
        image = (root / "look" / f"{model}.webp").read_bytes()
        assert image[8:12] == b"WEBP" and len(image) > 8000
        glb = (root / f"{model}.glb").read_bytes()
        assert glb[:4] == b"glTF" and len(glb) == int.from_bytes(glb[8:12], "little")
        data = json.loads(glb[20:20+int.from_bytes(glb[12:16], "little")])
        assert all("bufferView" in image for image in data["images"])
        assert {a["name"] for a in data["animations"]} == {"Attack", "Think", "Idle", "Play", "Hit"}
        if owner == "battle_spirits_shinomiya_mai":
            # Native KK keeps its own hand, head and face rig throughout the animation.
            joints = {data["nodes"][j]["name"] for skin in data["skins"] for j in skin["joints"]}
            assert {"cf_j_head", "cf_j_spine03", "cf_j_index02_R", "cf_J_FaceBase",
                    "cf_J_ChinLow", "cf_J_MouthBase_rx", "cf_d_sk_top"} <= joints
            slots = {"Shin000": 1, "Shin001": 0, "Shin002": 4, "Shin003": 2}
            assert data["asset"]["extras"]["KK_coordinate"] == slots[model]
        else:
            assert {"b_C_Head", "b_C_Chest", "h_R_Index_2"} <= {node["name"] for node in data["nodes"]}
        targets = {key for m in data["meshes"] for key in m.get("extras", {}).get("targetNames", [])}
        if model.startswith(("Cost", "Resc")):
            # The rabbit head and UR-D helmet use rigid geometry in the supplied FBX.
            assert not targets
            index = next(i for i, node in enumerate(data["nodes"]) if node["name"] == "b_C_Head")
            for clip in data["animations"]:
                assert any(ch["target"] == {"node": index, "path": "rotation"} for ch in clip["channels"])
        else:
            assert {"Close", "Damage", "Anger", "Happy", "Shock"} <= targets
        if owner == "battle_spirits_shinomiya_mai":
            assert {"Brow_Anger", "Brow_Sad", "Lip_A", "Lip_Smile", "Thinking"} <= targets
        assert all(not name.startswith("Portrait") for name in targets)


def test_local_guest_models_need_both_files_but_profiles_travel(tmp_path):
    from zz.web.profiles import _installed_guest_looks

    mai, dan = "battle_spirits_shinomiya_mai", "battle_spirits_bashin_dan"
    assert _installed_guest_looks(tmp_path) == {}
    (tmp_path / "look").mkdir()
    (tmp_path / "look" / "Shin000.webp").touch()
    (tmp_path / "Dans000.glb").touch()
    assert _installed_guest_looks(tmp_path) == {}
    (tmp_path / "Shin000.glb").touch()
    assert list(_installed_guest_looks(tmp_path)[mai]) == ["Shin000"]
    looks = ["Shin000", "Shin001", "Shin002", "Shin003"]
    for model in looks[1:]:
        (tmp_path / f"{model}.glb").touch()
        assert model not in _installed_guest_looks(tmp_path)[mai]
        (tmp_path / "look" / f"{model}.webp").touch()
    assert list(_installed_guest_looks(tmp_path)[mai]) == looks
    for owner, model in [(mai, name) for name in looks] + [(dan, "Dans000")]:
        profile = {"codemanId": owner, "outfitId": model, "playmatId": None}
        assert normalize_profile(profile) == profile
        for other in [None, dan if owner == mai else mai]:
            assert "outfitId" not in normalize_profile({**profile, "codemanId": other})

def test_each_numbered_pilot_has_every_supplied_variant():
    families = "Poli Nurs Idol Neet Thie Cost Deal Ente Dete Cart Resc Figh Tail Maid Masc Wrec".split()
    for number, family in enumerate(families, 1):
        owner, = [key for key in WARDROBE if key.startswith(f"codeman_{number:02d}_")]
        variants = {"000", "001", "200", "300"}
        if family not in {"Cost", "Masc", "Resc"}:
            variants.add("400")
        if family == "Wrec":
            variants.add("100")
        assert set(WARDROBE[owner]) == {family + suffix for suffix in variants}


@pytest.mark.parametrize(("who","model"), [("guest_asuna","Asun000"), ("guest_kirito","Kiri000")])
def test_sao_outfits_keep_difficulty_and_survive_save_and_network(tmp_path, who, model):
    profile = {"codemanId":None, "playmatId":"mat", "outfitId":model}
    assert normalize_profile({"codemanId":who, "playmatId":"mat"}) == profile
    assert normalize_profile(profile) == profile
    assert "outfitId" not in normalize_profile({**profile, "codemanId":"codeman_01_ash_claude"})
    store = SettingsStore(tmp_path)
    store.save({"playerProfile":profile, "opponentProfile":profile})
    assert store.load()["playerProfile"] == store.load()["opponentProfile"] == profile
    serialize_client_message({"messageId":"sao", "protocolVersion":PROTOCOL_VERSION, "type":"SELECT_DECK",
        "payload":{"deck":{"CARD_001":1}, "forces":["F01","F02"], "profile":profile}})
