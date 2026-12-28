from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from zz.web.assets import AssetIndex, DEFAULT_CLEAN_GRAPH_ROOT


DEFAULT_CHARACTERS_PATH = DEFAULT_CLEAN_GRAPH_ROOT / "characters" / "characters.json"
SELECTABLE_CHARACTER_ROLES = {"codeman", "guest_character"}
HOME_GUIDE_CHARACTER_ID = "home_guide_operator"
KOUHOU_AI_MINA_CHARACTER_ID = "kouhou_ai_mina"


# Model ID -> eye line and crown height in metres. Only these local files
# can be resolved by the wardrobe. Guest appearances never create an AI policy.
WARDROBE = {
    "codeman_01_ash_claude": {
        "Poli000": [1.67826, 1.8329],
        "Poli001": [1.67826, 1.8329],
        "Poli200": [1.67826, 1.82627],
        "Poli300": [1.67826, 1.82751],
        "Poli400": [1.67826, 1.83877],
    },
    "codeman_02_eilietta_lash": {
        "Nurs000": [1.5787, 1.7595],
        "Nurs001": [1.5787, 1.7595],
        "Nurs200": [1.5787, 1.7705],
        "Nurs300": [1.5787, 1.7282],
        "Nurs400": [1.5787, 1.7199],
    },
    "codeman_03_nonoin_nillon": {
        "Idol000": [1.5398, 1.7029],
        "Idol001": [1.5398, 1.7029],
        "Idol200": [1.5398, 1.7312],
        "Idol300": [1.5398, 1.7369],
        "Idol400": [1.5398, 1.7029],
    },
    "codeman_04_hinaria_darkend": {
        "Neet000": [1.3198, 1.5568],
        "Neet001": [1.3198, 1.5568],
        "Neet200": [1.3198, 1.5402],
        "Neet300": [1.3198, 1.4763],
        "Neet400": [1.3198, 1.4763],
    },
    "codeman_05_ranburn_tidal": {
        "Thie000": [1.73283, 1.90804],
        "Thie001": [1.73283, 1.90804],
        "Thie200": [1.73283, 1.90804],
        "Thie300": [1.73283, 1.90804],
        "Thie400": [1.73283, 1.90804],
    },
    "codeman_06_leites_wondercall": {
        "Cost000": [1.34311, 1.82791],
        "Cost001": [1.34311, 1.82791],
        "Cost200": [1.34311, 1.82791],
        "Cost300": [1.34311, 1.82791],
    },
    "codeman_07_medilla_barani": {
        "Deal000": [1.5828, 1.7956],
        "Deal001": [1.5828, 1.7956],
        "Deal200": [1.5828, 1.7705],
        "Deal300": [1.5828, 1.7493],
        "Deal400": [1.5828, 1.7287],
    },
    "codeman_08_yorusuke_yorraiha": {
        "Ente000": [1.69946, 1.85657],
        "Ente001": [1.69946, 1.85657],
        "Ente200": [1.69946, 1.85657],
        "Ente300": [1.69946, 1.85657],
        "Ente400": [1.69946, 1.85657],
    },
    "codeman_09_charlotte_seems": {
        "Dete000": [1.6016, 1.7702],
        "Dete001": [1.6016, 1.7702],
        "Dete200": [1.6016, 1.8024],
        "Dete300": [1.6016, 1.7591],
        "Dete400": [1.6016, 1.7488],
    },
    "codeman_10_youkili_rindou": {
        "Cart000": [1.49206, 1.65673],
        "Cart001": [1.49206, 1.65673],
        "Cart200": [1.49206, 1.65673],
        "Cart300": [1.49206, 1.65673],
        "Cart400": [1.49206, 1.65673],
    },
    "codeman_11_ur_d": {
        "Resc000": [1.7671, 1.914],
        "Resc001": [1.7671, 1.914],
        "Resc200": [1.7671, 1.92818],
        "Resc300": [1.7671, 1.914],
    },
    "codeman_12_kyiran_kutchram": {
        "Figh000": [1.4335, 1.5884],
        "Figh001": [1.4335, 1.5884],
        "Figh200": [1.4335, 1.6153],
        "Figh300": [1.4335, 1.5884],
        "Figh400": [1.4337, 1.5886],
    },
    "codeman_13_hughtlom_aubreykahn": {
        "Tail000": [1.69632, 1.85665],
        "Tail001": [1.69632, 1.85665],
        "Tail200": [1.69632, 1.85665],
        "Tail300": [1.69632, 1.85665],
        "Tail400": [1.69632, 1.85665],
    },
    "codeman_14_finserra_lauracef": {
        "Maid000": [1.6592, 1.8529],
        "Maid001": [1.6592, 1.8529],
        "Maid200": [1.6592, 1.8481],
        "Maid300": [1.6592, 1.8445],
        "Maid400": [1.6592, 1.81],
    },
    "codeman_15_pimota_unknown": {
        "Masc000": [1.11524, 1.66693],
        "Masc001": [1.11524, 1.66693],
        "Masc200": [1.11524, 1.8436],
        "Masc300": [1.11524, 1.66693],
    },
    "codeman_16_rowill_devira_lewill_devira": {
        "Wrec000": [1.3871, 1.5543],
        "Wrec001": [1.3871, 1.5543],
        "Wrec100": [1.387, 1.5543],
        "Wrec200": [1.3871, 1.5543],
        "Wrec300": [1.3883, 1.5556],
        "Wrec400": [1.3883, 1.5556],
    },
    "kouhou_ai_mina": {
        "Publ000": [1.5269, 1.6812],
    },
    "guest_kirito": {
        "Kiri000": [1.48931, 1.65398],
    },
    "guest_asuna": {
        "Asun000": [1.4785, 1.6307],
    },
}

# Both SAO guests use the ordinary difficulty policy. Carry the outfit in
# the profile and keep the AI owner empty, including pre-existing Asuna saves.
SAO_GUESTS = {
    "guest_kirito": ("Kiri000", "桐人", "キリト", "Kirito", "#81b9dc"),
    "guest_asuna": ("Asun000", "亚丝娜", "アスナ", "Asuna", "#f8a08c"),
}
SAO_MODEL_OWNERS = {row[0]: owner for owner, row in SAO_GUESTS.items()}


# Media-free servers and peers with missing files still need to validate
# guest outfit IDs without requiring a local copy of the model.
_GUEST_LOOKS = {
    "battle_spirits_shinomiya_mai": {
        "Shin000": [1.39146, 1.53676],
        "Shin001": [1.39146, 1.53559],
        "Shin002": [1.39946, 1.56095],
        "Shin003": [1.39146, 1.53413],
    },
    "battle_spirits_bashin_dan": {
        "Dans000": [1.5832, 1.8118],
    },
}


def _installed_guest_looks(folder: Path) -> dict[str, dict[str, list[float]]]:
    installed = {}
    for owner, outfits in _GUEST_LOOKS.items():
        available = {
            model: frame for model, frame in outfits.items()
            if (folder / f"{model}.glb").is_file()
            and (folder / "look" / f"{model}.webp").is_file()
        }
        if available:
            installed[owner] = available
    return installed


WARDROBE.update(_installed_guest_looks(Path(__file__).parent / "static" / "duel3d"))


def outfit_fields(codeman_id: str | None, model: Any) -> dict[str, str]:
    if not isinstance(model, str):
        return {}
    if codeman_id:
        valid = model in WARDROBE.get(codeman_id, {}) or model in _GUEST_LOOKS.get(codeman_id, {})
    else:
        # Existing empty profiles use the two demonstration pilots.
        valid = any(model in WARDROBE[key] for key in (
            "codeman_09_charlotte_seems", "codeman_16_rowill_devira_lewill_devira", *SAO_GUESTS,
        ))
    return {"outfitId": model} if valid else {}


def _safe_id(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or "/" in text or "\\" in text or ".." in text:
        return None
    return text


def normalize_profile(raw: Any) -> dict[str, str | None]:
    if not isinstance(raw, dict):
        raw = {}
    codeman_id = _safe_id(raw.get("codemanId"))
    if codeman_id in SAO_GUESTS:
        raw = {**raw, "outfitId": SAO_GUESTS[codeman_id][0]}
        codeman_id = None
    return {
        "codemanId": codeman_id,
        **outfit_fields(codeman_id, raw.get("outfitId")),
        "playmatId": _safe_id(raw.get("playmatId")),
    }


def _load_character_entries(path: Path | None = None) -> list[dict[str, Any]]:
    source_path = path or DEFAULT_CHARACTERS_PATH
    if not source_path.exists():
        return []
    try:
        data = json.loads(source_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    characters = data.get("characters") if isinstance(data, dict) else None
    if not isinstance(characters, list):
        return []
    return [item for item in characters if isinstance(item, dict)]


def _character_asset_url(asset_index: AssetIndex, character_id: str, *kinds: str) -> str | None:
    for kind in kinds:
        url = asset_index.character_asset_url(character_id, kind)
        if url:
            return url
    return None


def character_catalog(asset_index: AssetIndex) -> list[dict[str, Any]]:
    characters: list[dict[str, Any]] = []
    character_path = (
        asset_index.clean_graph_root / "characters" / "characters.json"
        if asset_index.clean_graph_root is not None
        else DEFAULT_CHARACTERS_PATH
    )
    for entry in _load_character_entries(character_path):
        character_id = _safe_id(entry.get("id"))
        role = str(entry.get("role") or "").strip()
        if character_id is None or role not in SELECTABLE_CHARACTER_ROLES:
            continue
        portrait_url = _character_asset_url(asset_index, character_id, "portrait")
        characters.append({
            "id": character_id,
            "role": role,
            "number": entry.get("official_number"),
            "nameJp": str(entry.get("name_ja") or character_id),
            "nameZh": str(entry.get("name_zh") or ""),
            "nameEn": str(entry.get("name_en") or ""),
            "catchphraseJp": str(entry.get("catchphrase_ja") or ""),
            "catchphraseZh": str(entry.get("catchphrase_zh") or ""),
            "catchphraseEn": str(entry.get("catchphrase_en") or ""),
            "profileJp": str(entry.get("profile_ja") or entry.get("profile_note") or ""),
            "profileEn": str(entry.get("profile_en") or ""),
            "color": str(entry.get("color") or ""),
            "assetUrl": portrait_url,
            "portraitUrl": portrait_url,
            "thumbnailUrl": portrait_url,
        })
    if not any(item["id"] == KOUHOU_AI_MINA_CHARACTER_ID for item in characters):
        mina = kouhou_ai_mina_catalog(asset_index)
        if mina is not None:
            characters.append(mina)
    # Use the bundled illustrations even with an older external character pack.
    for owner, (model, zh, jp, en, color) in SAO_GUESTS.items():
        portrait = f"/static/duel3d/{model}.png"
        guest = next((item for item in characters if item["id"] == owner), None)
        if guest is None:
            guest = {}
            characters.append(guest)
        guest.update({
            "id": owner, "role": "guest_character", "number": None,
            "nameZh": zh, "nameJp": jp, "nameEn": en, "color": color,
            "catchphraseZh": "刀剑神域", "catchphraseJp": "ソードアート・オンライン",
            "catchphraseEn": "Sword Art Online", "profileJp": "", "profileEn": "",
            "assetUrl": portrait, "portraitUrl": portrait, "thumbnailUrl": portrait,
            "appearanceModel": model,
        })
    characters.sort(key=lambda item: (
        0 if item["role"] == "codeman" else 1,
        item["number"] or "99",
        item["nameJp"],
        item["id"],
    ))
    return characters


def kouhou_ai_mina_catalog(asset_index: AssetIndex) -> dict[str, Any] | None:
    asset_url = _character_asset_url(asset_index, KOUHOU_AI_MINA_CHARACTER_ID, "portrait")
    if not asset_url:
        return None
    return {
        "id": KOUHOU_AI_MINA_CHARACTER_ID,
        "role": "guest_character",
        "number": "mina",
        "nameJp": "広報AIミーナ",
        "nameZh": "宣传 AI ミーナ",
        "nameEn": "Publicity AI Mina",
        "catchphraseJp": "ZENONZARD ナビゲーター",
        "catchphraseZh": "ZENONZARD 导航员",
        "catchphraseEn": "ZENONZARD navigator",
        "profileJp": "",
        "profileEn": "",
        "color": "#32d5c8",
        "assetUrl": asset_url,
        "portraitUrl": asset_url,
        "thumbnailUrl": asset_url,
    }


def home_guide_catalog(asset_index: AssetIndex) -> dict[str, Any] | None:
    asset_url = _character_asset_url(asset_index, HOME_GUIDE_CHARACTER_ID, "portrait")
    if not asset_url:
        return None
    return {
        "id": HOME_GUIDE_CHARACTER_ID,
        "nameJp": "広報AIミーナ",
        "nameZh": "宣传 AI ミーナ",
        "role": "home_guide",
        "assetUrl": asset_url,
        "portraitUrl": asset_url,
    }


def profile_dto(raw: Any, asset_index: AssetIndex) -> dict[str, Any]:
    profile = normalize_profile(raw)
    characters_by_id = {item["id"]: item for item in character_catalog(asset_index)}
    owner = profile["codemanId"] or SAO_MODEL_OWNERS.get(profile.get("outfitId") or "")
    codeman = characters_by_id.get(owner or "")
    if codeman is None:
        profile["codemanId"] = None
    playmat_url = asset_index.playmat_url(profile["playmatId"])
    if playmat_url is None:
        profile["playmatId"] = None
    return {
        "codemanId": profile["codemanId"],
        "codeman": codeman,
        **outfit_fields(profile["codemanId"], profile.get("outfitId")),
        "playmatId": profile["playmatId"],
        "playmatUrl": playmat_url,
    }
