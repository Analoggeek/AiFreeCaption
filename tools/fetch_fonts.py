#!/usr/bin/env python3
"""Build the bundled caption font pack for AI Caption Pro.

AI Caption Pro ships its caption fonts so that the burned-in video always uses
exactly the same typeface that the live preview shows - even with no internet
connection and no fonts installed on the machine.

All fonts come from the Google Fonts repository (https://github.com/google/fonts)
and are licensed under the SIL Open Font License 1.1 (see shared/fonts/licenses).

Usage:
    python tools/fetch_fonts.py                      # download + build
    python tools/fetch_fonts.py --tarball fonts.tar.gz
    python tools/fetch_fonts.py --only anton poppins-black

Outputs:
    shared/fonts/*.ttf
    shared/fonts/fonts.json          (manifest: family, file, metrics, scripts)
    shared/fonts/licenses/*.txt      (OFL texts)
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "shared" / "fonts"
LICENSE_DIR = OUT_DIR / "licenses"
TARBALL_URL = "https://codeload.github.com/google/fonts/tar.gz/refs/heads/main"
ARCHIVE_PREFIX = "fonts-main/"

# id, source path inside the Google Fonts repo, variable axes to pin, license dir
FONT_SPECS: list[dict] = [
    # --- Latin display faces -------------------------------------------------
    {"id": "anton", "src": "ofl/anton/Anton-Regular.ttf", "license": "anton"},
    {"id": "bebas-neue", "src": "ofl/bebasneue/BebasNeue-Regular.ttf", "license": "bebasneue"},
    {"id": "montserrat-black", "src": "ofl/montserrat/Montserrat[wght].ttf", "axes": {"wght": 900}, "license": "montserrat"},
    {"id": "montserrat-extra-bold", "src": "ofl/montserrat/Montserrat[wght].ttf", "axes": {"wght": 800}, "license": "montserrat"},
    {"id": "archivo-black", "src": "ofl/archivoblack/ArchivoBlack-Regular.ttf", "license": "archivoblack"},
    {"id": "bangers", "src": "ofl/bangers/Bangers-Regular.ttf", "license": "bangers"},
    {"id": "titan-one", "src": "ofl/titanone/TitanOne-Regular.ttf", "license": "titanone"},
    {"id": "lilita-one", "src": "ofl/lilitaone/LilitaOne-Regular.ttf", "license": "lilitaone"},
    {"id": "bowlby-one", "src": "ofl/bowlbyone/BowlbyOne-Regular.ttf", "license": "bowlbyone"},
    {"id": "league-gothic", "src": "ofl/leaguegothic/LeagueGothic[wdth].ttf", "axes": {"wdth": 100}, "license": "leaguegothic"},
    {"id": "oswald-bold", "src": "ofl/oswald/Oswald[wght].ttf", "axes": {"wght": 700}, "license": "oswald"},
    {"id": "fredoka-bold", "src": "ofl/fredoka/Fredoka[wdth,wght].ttf", "axes": {"wght": 700, "wdth": 100}, "license": "fredoka"},
    {"id": "righteous", "src": "ofl/righteous/Righteous-Regular.ttf", "license": "righteous"},
    {"id": "staatliches", "src": "ofl/staatliches/Staatliches-Regular.ttf", "license": "staatliches"},
    {"id": "bungee", "src": "ofl/bungee/Bungee-Regular.ttf", "license": "bungee"},
    {"id": "space-mono-bold", "src": "ofl/spacemono/SpaceMono-Bold.ttf", "license": "spacemono"},
    {"id": "inter-extra-bold", "src": "ofl/inter/Inter[opsz,wght].ttf", "axes": {"wght": 800, "opsz": 32}, "license": "inter"},
    {"id": "inter-medium", "src": "ofl/inter/Inter[opsz,wght].ttf", "axes": {"wght": 500, "opsz": 14}, "license": "inter"},
    # --- Latin + Devanagari --------------------------------------------------
    {"id": "poppins-black", "src": "ofl/poppins/Poppins-Black.ttf", "license": "poppins"},
    {"id": "poppins-extra-bold", "src": "ofl/poppins/Poppins-ExtraBold.ttf", "license": "poppins"},
    {"id": "poppins-bold", "src": "ofl/poppins/Poppins-Bold.ttf", "license": "poppins"},
    {"id": "poppins-semi-bold", "src": "ofl/poppins/Poppins-SemiBold.ttf", "license": "poppins"},
    {"id": "poppins-medium", "src": "ofl/poppins/Poppins-Medium.ttf", "license": "poppins"},
    {"id": "poppins-regular", "src": "ofl/poppins/Poppins-Regular.ttf", "license": "poppins"},
    {"id": "baloo-2-extra-bold", "src": "ofl/baloo2/Baloo2[wght].ttf", "axes": {"wght": 800}, "license": "baloo2"},
    # --- Latin + Thai --------------------------------------------------------
    {"id": "kanit-black", "src": "ofl/kanit/Kanit-Black.ttf", "license": "kanit"},
    {"id": "kanit-bold", "src": "ofl/kanit/Kanit-Bold.ttf", "license": "kanit"},
    # --- Cyrillic ------------------------------------------------------------
    {"id": "russo-one", "src": "ofl/russoone/RussoOne-Regular.ttf", "license": "russoone"},
    # --- Arabic --------------------------------------------------------------
    {"id": "tajawal-black", "src": "ofl/tajawal/Tajawal-Black.ttf", "license": "tajawal"},
    {"id": "tajawal-extra-bold", "src": "ofl/tajawal/Tajawal-ExtraBold.ttf", "license": "tajawal"},
    # --- Hebrew --------------------------------------------------------------
    {"id": "assistant-extra-bold", "src": "ofl/assistant/Assistant[wght].ttf", "axes": {"wght": 800}, "license": "assistant"},
    {"id": "secular-one", "src": "ofl/secularone/SecularOne-Regular.ttf", "license": "secularone"},
    # --- Emoji ---------------------------------------------------------------
    {
        # The Google Fonts copy is a COLRv1/SVG build that libass cannot draw
        # completely.  This is the classic CBDT bitmap build, which FreeType
        # (and therefore libass/FFmpeg) renders everywhere.
        "id": "noto-color-emoji",
        "repo": "googlefonts/noto-emoji",
        "src": "2D/fonts/NotoColorEmoji.ttf",
        "license_src": "LICENSE",
        "license": "notocoloremoji",
        "subset": "emoji",
    },
]

# Representative code points used to detect script coverage.
SCRIPT_PROBES: dict[str, list[int]] = {
    "latin": [0x41, 0x61, 0xE9, 0x20AC],
    "cyrillic": [0x410, 0x44F],
    "devanagari": [0x915, 0x939],
    "arabic": [0x628, 0x647],
    "hebrew": [0x5D0, 0x5D1],
    "thai": [0x0E01, 0x0E02],
    "cjk": [0x6F22, 0x3042, 0xAC00],
    "emoji": [0x1F600, 0x1F525],
}

WEIGHT_NAMES = {
    100: "Thin", 200: "ExtraLight", 300: "Light", 400: "Regular", 500: "Medium",
    600: "SemiBold", 700: "Bold", 800: "ExtraBold", 900: "Black",
}


def download_tarball(dest: Path) -> Path:
    print(f"Downloading {TARBALL_URL} ..", flush=True)
    tmp = dest.with_suffix(".part")
    with urllib.request.urlopen(TARBALL_URL) as resp, open(tmp, "wb") as fh:
        shutil.copyfileobj(resp, fh, length=1 << 20)
    tmp.rename(dest)
    return dest


def github_json(url: str) -> dict:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "ai-caption-pro-font-fetch"}
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request) as response:
        return json.loads(response.read().decode("utf-8"))


def fetch_github_file(repo: str, path: str, branch: str = "main") -> bytes:
    """Download one file from a GitHub repo through the REST API.

    Used for the emoji font: the noto-emoji repository is far too large to
    fetch as a tarball.  Set GITHUB_TOKEN to avoid the anonymous rate limit.
    """
    tree = github_json(f"https://api.github.com/repos/{repo}/git/trees/{branch}?recursive=1")
    entry = next((e for e in tree.get("tree", []) if e.get("path") == path), None)
    if entry is None:
        raise SystemExit(f"{path} not found in {repo}@{branch}")
    blob = github_json(f"https://api.github.com/repos/{repo}/git/blobs/{entry['sha']}")
    return base64.b64decode(blob["content"])


def read_name(font: TTFont, name_id: int) -> str | None:
    rec = font["name"].getDebugName(name_id)
    return rec.strip() if rec else None


def _set_name(font: TTFont, name_id: int, value: str) -> None:
    name_table = font["name"]
    name_table.names = [n for n in name_table.names if n.nameID != name_id]
    name_table.setName(value, name_id, 3, 1, 0x409)  # Windows / Unicode BMP / en-US
    name_table.setName(value, name_id, 1, 0, 0)  # Mac / Roman / English


def rename_instance(font: TTFont, weight: int) -> None:
    """Give every static instance a unique, weight-qualified family name.

    libass can only ask for "family + bold flag", so two weights of the same
    family would be indistinguishable.  Naming them "Poppins Black",
    "Poppins Bold", ... (exactly like Google Fonts' own static files do) lets
    the renderer address each weight unambiguously, in libass and in CSS.
    """
    base = read_name(font, 16) or read_name(font, 1) or "Caption Font"
    weight_name = WEIGHT_NAMES.get(weight, "Regular")
    # Drop a weight word from the base name only when it merely repeats the
    # weight class ("Poppins Black" @ 900 -> "Poppins").  A single-weight family
    # such as "Archivo Black" (@ 400) keeps its name.
    suffix = f" {weight_name}"
    if weight_name != "Regular" and base.endswith(suffix):
        base = base[: -len(suffix)]
    italic = bool(font["OS/2"].fsSelection & 0x01)
    style_name = f"{weight_name}{' Italic' if italic else ''}" if weight != 400 or italic else "Regular"

    if weight == 400 and not italic:
        family = base
    else:
        family = f"{base} {style_name}"
    full_name = base if style_name == "Regular" else f"{base} {style_name}"
    postscript = base.replace(" ", "") + ("" if style_name == "Regular" else "-" + style_name.replace(" ", ""))

    _set_name(font, 1, family)
    _set_name(font, 2, "Regular" if not italic else "Italic")
    _set_name(font, 3, f"{postscript};AI Caption Pro")
    _set_name(font, 4, full_name)
    _set_name(font, 6, postscript)
    _set_name(font, 16, base)
    _set_name(font, 17, style_name)
    # Bold / italic / regular flags must agree with the new names.
    selection = font["OS/2"].fsSelection & ~0x61  # clear ITALIC + BOLD + REGULAR
    mac_style = font["head"].macStyle & ~0x03
    if italic:
        selection |= 0x01
        mac_style |= 0x02
    if weight >= 700:
        selection |= 0x20
        mac_style |= 0x01
    if weight == 400 and not italic:
        selection |= 0x40
    font["OS/2"].fsSelection = selection
    font["head"].macStyle = mac_style
    # Drop the "preferred family" (nameID 21) so fontconfig does not merge weights.
    font["name"].names = [n for n in font["name"].names if n.nameID != 21]


def css_weight(font: TTFont) -> int:
    os2 = font["OS/2"]
    weight = getattr(os2, "usWeightClass", 400)
    return int(weight) if 1 <= int(weight) <= 1000 else 400


def vertical_metrics(font: TTFont) -> dict:
    """Vertical metrics in em units, using the same source libass uses.

    libass overrides FreeType's face metrics with the OS/2 *Win* ascent/descent
    ("mimicking GDI") and then requests FT_SIZE_REQUEST_TYPE_REAL_DIM, i.e. the
    ASS font size is the height (winAscent + winDescent), not the em size.
    Verified by rendering every bundled font with libass and measuring pixels.
    """
    upem = font["head"].unitsPerEm
    os2 = font["OS/2"]
    win_asc, win_desc = os2.usWinAscent, os2.usWinDescent
    if win_asc + win_desc == 0:  # pragma: no cover - all shipped fonts have Win metrics
        win_asc = font["hhea"].ascent
        win_desc = -font["hhea"].descent
    return {
        "winAscent": round(win_asc / upem, 4),
        "winDescent": round(win_desc / upem, 4),
        "assSizeRatio": round((win_asc + win_desc) / upem, 4),
        "capHeight": round(getattr(os2, "sCapHeight", 0) / upem, 4) if getattr(os2, "sCapHeight", 0) else 0.7,
        "xHeight": round(getattr(os2, "sxHeight", 0) / upem, 4) if getattr(os2, "sxHeight", 0) else 0.5,
    }


# Representative text per script, used to measure how far real caption text
# rises above and drops below the baseline.  The engine uses these values to
# place a caption block against its anchor without the baseline jumping
# between cues.
INK_SAMPLES: dict[str, str] = {
    "latin": "HXO\u00c1\u00c9\u00cd\u00d3\u00da\u00c5gjpqy\u00e7",
    "cyrillic": "\u0419\u0429\u042a\u042b\u042c\u042d\u042e\u042f",
    "greek": "\u0386\u0388\u0389\u038a\u038c\u038e\u038f\u03aa\u03ab",
    "devanagari": "\u0908\u0910\u090a\u0914\u0902\u0901\u0903\u0943\u0944",
    "arabic": "\u0623\u0625\u0622\u0627\u0644\u062c\u062d\u064a\u0649",
    "hebrew": "\u05d0\u05d1\u05d2\u05dd\u05df\u05e3\u05e5",
    "thai": "\u0e1b\u0e35\u0e1d\u0e1f\u0e0e\u0e0f",
}


def ink_metrics(font: TTFont, scripts: list[str]) -> dict:
    """Ink ascent/descent (em units) of typical text, shaped with HarfBuzz.

    Returned per script, e.g. ``{"latin": [0.95, 0.24], "devanagari": [1.13, 0.5]}``.
    The engine uses the values of the spoken language's script to place a
    caption block against its anchor without the baseline jumping between cues.
    """
    upem = font["head"].unitsPerEm
    result: dict[str, list[float]] = {}
    hb = None
    try:
        import uharfbuzz as _hb

        hb = _hb
        blob = hb.Blob.from_file_path(font.reader.file.name)
        face = hb.Face(blob)
        hb_font = hb.Font(face)
    except Exception:  # pragma: no cover - optional dependency
        hb = None

    for script in scripts:
        sample = INK_SAMPLES.get(script)
        if not sample:
            continue
        ascent = descent = 0.0
        if hb is not None:
            buf = hb.Buffer()
            buf.add_str(sample)
            buf.guess_segment_properties()
            hb.shape(hb_font, buf, {})
            for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
                extents = hb_font.get_glyph_extents(info.codepoint)
                if extents is None:
                    continue
                top = pos.y_offset + extents.y_bearing
                ascent = max(ascent, top)
                descent = max(descent, -(top + extents.height))
        else:  # pragma: no cover - fallback without HarfBuzz
            try:
                from fontTools.pens.boundsPen import BoundsPen

                cmap = font.getBestCmap()
                glyph_set = font.getGlyphSet()
                for ch in sample:
                    name = cmap.get(ord(ch))
                    if not name:
                        continue
                    pen = BoundsPen(glyph_set)
                    glyph_set[name].draw(pen)
                    if pen.bounds:
                        _, y_min, _, y_max = pen.bounds
                        ascent = max(ascent, y_max)
                        descent = max(descent, -y_min)
            except Exception:
                continue
        if ascent > 0:
            result[script] = [round(ascent / upem, 4), round(descent / upem, 4)]
    return {"ink": result}


def avg_char_width(font: TTFont, text: str) -> float:
    """Average advance width (in em) for *text* - used for line-length estimates."""
    cmap = font.getBestCmap()
    hmtx = font["hmtx"]
    upem = font["head"].unitsPerEm
    total = 0.0
    count = 0
    for ch in text:
        glyph = cmap.get(ord(ch))
        if glyph is None:
            continue
        total += hmtx[glyph][0]
        count += 1
    return round(total / count / upem, 4) if count else 0.6


def detect_scripts(font: TTFont) -> list[str]:
    cmap = font.getBestCmap()
    scripts = []
    for script, probes in SCRIPT_PROBES.items():
        if all(cp in cmap for cp in probes):
            scripts.append(script)
    return scripts


# The full Noto Color Emoji font is ~25 MB.  Captions only ever need the
# everyday pictographs, so the bundled copy is subset to these blocks.
EMOJI_RANGES: list[tuple[int, int]] = [
    (0x00A9, 0x00AE),    # (c) (r) tm
    (0x203C, 0x2049),    # !! ??
    (0x2122, 0x2122),    # TM
    (0x2194, 0x21AA),    # arrows
    (0x231A, 0x23FA),    # watch, media controls
    (0x24C2, 0x24C2),
    (0x25AA, 0x25FE),    # geometric shapes
    (0x2600, 0x27BF),    # misc symbols + dingbats
    (0x2934, 0x2935),
    (0x2B00, 0x2BFF),    # arrows, stars
    (0x3030, 0x3030),
    (0x303D, 0x303D),
    (0x3297, 0x3299),
    (0x1F000, 0x1F0FF),  # mahjong, cards
    (0x1F100, 0x1F1FF),  # enclosed, flags (regional indicators)
    (0x1F200, 0x1F2FF),  # enclosed ideographic
    (0x1F300, 0x1F5FF),  # symbols & pictographs
    (0x1F600, 0x1F64F),  # emoticons
    (0x1F680, 0x1F6FF),  # transport & map
    (0x1F700, 0x1F77F),  # alchemical
    (0x1F780, 0x1F7FF),  # geometric shapes extended
    (0x1F800, 0x1F8FF),  # supplemental arrows
    (0x1F900, 0x1F9FF),  # supplemental symbols & pictographs
    (0x1FA00, 0x1FAFF),  # symbols & pictographs extended-A
]


def subset_emoji(font: TTFont) -> TTFont:
    """Keep only the common emoji blocks of a colour bitmap font."""
    from fontTools import subset

    unicodes: set[int] = set()
    cmap = font.getBestCmap()
    for start, end in EMOJI_RANGES:
        unicodes.update(cp for cp in range(start, end + 1) if cp in cmap)

    options = subset.Options()
    options.layout_features = ["*"]
    options.name_IDs = ["*"]
    options.name_legacy = True
    options.name_languages = ["*"]
    options.notdef_outline = True
    options.recalc_bounds = True
    options.drop_tables = ["DSIG"]
    subsetter = subset.Subsetter(options=options)
    subsetter.populate(unicodes=unicodes)
    subsetter.subset(font)
    return font


def build_font(spec: dict, tar: tarfile.TarFile | None, out_dir: Path) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp) / "font.ttf"
        if spec.get("repo", "google/fonts") == "google/fonts":
            member = ARCHIVE_PREFIX + spec["src"]
            try:
                extracted = tar.extractfile(member) if tar is not None else None
            except KeyError as exc:  # pragma: no cover
                raise SystemExit(f"font not found in archive: {member}") from exc
            if extracted is None:  # pragma: no cover
                raise SystemExit(f"font is not a regular file: {member}")
            with open(tmp_path, "wb") as fh:
                shutil.copyfileobj(extracted, fh)
        else:
            data = fetch_github_file(spec["repo"], spec["src"])
            tmp_path.write_bytes(data)
        font = TTFont(tmp_path)

        if spec.get("axes"):
            try:
                font = instancer.instantiateVariableFont(
                    font, spec["axes"], inplace=True, updateFontNames=True
                )
            except ValueError:
                # Some fonts have a STAT table without an entry for the pinned
                # location; pin the axes anyway and name the instance ourselves.
                font = instancer.instantiateVariableFont(
                    font, spec["axes"], inplace=True, updateFontNames=False
                )

        weight = css_weight(font)
        rename_instance(font, weight)
        if spec.get("subset") == "emoji":
            font = subset_emoji(font)

        file_name = f"{spec['id']}.ttf"
        target = out_dir / file_name
        font.save(target)
        font.close()

    # Re-open the saved file so the metrics describe exactly what ships.
    saved = TTFont(target)
    manifest = {
        "id": spec["id"],
        "family": read_name(saved, 1) or spec["id"],
        "subfamily": read_name(saved, 2) or "Regular",
        "fullName": read_name(saved, 4) or spec["id"],
        "postScriptName": read_name(saved, 6) or spec["id"],
        "typographicFamily": read_name(saved, 16),
        "typographicSubfamily": read_name(saved, 17),
        "file": file_name,
        "weight": weight,
        "weightName": WEIGHT_NAMES.get(weight, read_name(saved, 2) or "Regular"),
        "italic": bool(saved["OS/2"].fsSelection & 0x01),
        "scripts": detect_scripts(saved),
        **vertical_metrics(saved),
        "spaceWidth": avg_char_width(saved, " "),
        "upperAvgWidth": avg_char_width(saved, "ABCDEFGHIJKLMNOPQRSTUVWXYZ"),
        "mixedAvgWidth": avg_char_width(saved, "abcdefghijklmnopqrstuvwxyz"),
        "unitsPerEm": saved["head"].unitsPerEm,
        "bytes": target.stat().st_size,
        "license": "OFL-1.1",
        "source": f"https://github.com/{spec.get('repo', 'google/fonts')}/blob/main/{spec['src']}",
    }
    saved.close()
    return manifest


def copy_license(spec: dict, tar: tarfile.TarFile | None, out_dir: Path) -> None:
    license_dir = spec["license"]
    target = out_dir / f"{license_dir}-OFL.txt"
    if spec.get("license_src"):
        target.write_bytes(fetch_github_file(spec["repo"], spec["license_src"]))
        return
    member = f"{ARCHIVE_PREFIX}ofl/{license_dir}/OFL.txt"
    try:
        data = tar.extractfile(member) if tar is not None else None
    except KeyError:  # pragma: no cover
        data = None
    if data is None:  # pragma: no cover
        print(f"  ! missing license for {license_dir}", file=sys.stderr)
        return
    with open(target, "wb") as fh:
        shutil.copyfileobj(data, fh)


def refresh_manifest() -> int:
    """Recompute fonts.json from the font files that are already on disk."""
    manifest_path = OUT_DIR / "fonts.json"
    previous = {m["id"]: m for m in json.loads(manifest_path.read_text())["fonts"]}
    fonts = []
    for spec in FONT_SPECS:
        target = OUT_DIR / f"{spec['id']}.ttf"
        if not target.exists():
            continue
        font = TTFont(target)
        metrics = {
            "family": read_name(font, 1) or spec["id"],
            "subfamily": read_name(font, 2) or "Regular",
            "fullName": read_name(font, 4) or spec["id"],
            "postScriptName": read_name(font, 6) or spec["id"],
            "typographicFamily": read_name(font, 16),
            "typographicSubfamily": read_name(font, 17),
            "weight": css_weight(font),
            "weightName": WEIGHT_NAMES.get(css_weight(font), read_name(font, 2) or "Regular"),
            "italic": bool(font["OS/2"].fsSelection & 0x01),
            "scripts": detect_scripts(font),
            **vertical_metrics(font),
            **ink_metrics(font, detect_scripts(font)),
            "spaceWidth": avg_char_width(font, " "),
            "upperAvgWidth": avg_char_width(font, "ABCDEFGHIJKLMNOPQRSTUVWXYZ"),
            "mixedAvgWidth": avg_char_width(font, "abcdefghijklmnopqrstuvwxyz"),
            "unitsPerEm": font["head"].unitsPerEm,
            "bytes": target.stat().st_size,
        }
        font.close()
        entry = {**previous.get(spec["id"], {}), **metrics}
        entry.update({"id": spec["id"], "file": f"{spec['id']}.ttf", "license": "OFL-1.1",
                      "source": f"https://github.com/{spec.get('repo', 'google/fonts')}/blob/main/{spec['src']}"})
        fonts.append(entry)
    manifest_path.write_text(json.dumps({
        "$comment": "Generated by tools/fetch_fonts.py - do not edit by hand.",
        "license": "All bundled fonts are licensed under the SIL Open Font License 1.1 (see licenses/).",
        "fonts": fonts,
    }, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"refreshed {len(fonts)} font entries")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tarball", type=Path, help="use an already downloaded Google Fonts tarball")
    parser.add_argument("--only", nargs="*", help="only build these font ids")
    parser.add_argument("--metrics-only", action="store_true", help="recompute fonts.json from the TTFs already in shared/fonts")
    args = parser.parse_args()

    if args.metrics_only:
        return refresh_manifest()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    LICENSE_DIR.mkdir(parents=True, exist_ok=True)

    specs = FONT_SPECS
    if args.only:
        wanted = set(args.only)
        specs = [s for s in FONT_SPECS if s["id"] in wanted]

    with tempfile.TemporaryDirectory() as tmp:
        tarball = args.tarball or download_tarball(Path(tmp) / "fonts.tar.gz")
        manifests: list[dict] = []
        with tarfile.open(tarball, "r:gz") as tar:
            licenses_done: set[str] = set()
            for spec in specs:
                manifest = build_font(spec, tar, OUT_DIR)
                manifests.append(manifest)
                print(
                    f"  {manifest['id']:<24} {manifest['family']:<26} "
                    f"w{manifest['weight']:<4} k={manifest['assSizeRatio']:<6} "
                    f"{','.join(manifest['scripts']) or '-':<28} {manifest['bytes'] // 1024} KB"
                )
                if spec["license"] not in licenses_done:
                    copy_license(spec, tar, LICENSE_DIR)
                    licenses_done.add(spec["license"])

    # Merge with an existing manifest when only a subset was rebuilt.
    manifest_path = OUT_DIR / "fonts.json"
    existing: dict[str, dict] = {}
    if args.only and manifest_path.exists():
        existing = {m["id"]: m for m in json.loads(manifest_path.read_text())["fonts"]}
    for m in manifests:
        existing[m["id"]] = m
    ordered = [existing[s["id"]] for s in FONT_SPECS if s["id"] in existing]

    payload = {
        "$comment": "Generated by tools/fetch_fonts.py - do not edit by hand.",
        "license": "All bundled fonts are licensed under the SIL Open Font License 1.1 (see licenses/).",
        "fonts": ordered,
    }
    manifest_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    total = sum(m["bytes"] for m in ordered)
    print(f"\n{len(ordered)} fonts, {total / (1024 * 1024):.1f} MB -> {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
