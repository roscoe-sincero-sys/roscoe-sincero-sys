#!/usr/bin/env python3
"""Pick a random MP4 from Dead Buttons Theater and update README.md."""

from __future__ import annotations

import html
import json
import os
import random
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SOURCE_REPO = "roscoe-sincero-sys/dead-buttons-theater"
SOURCE_BRANCH = "main"
LIVE_SITE_URL = "https://roscoe-sincero-sys.github.io/dead-buttons-theater/"
ASSETS_API_URL = f"https://api.github.com/repos/{SOURCE_REPO}/contents/Assets?ref={SOURCE_BRANCH}"
EPISODES_JSON_URL = (
    f"https://raw.githubusercontent.com/{SOURCE_REPO}/{SOURCE_BRANCH}/data/episodes.json"
)
RAW_BASE_URL = f"https://raw.githubusercontent.com/{SOURCE_REPO}/{SOURCE_BRANCH}"

START_MARKER = "<!-- DEAD_BUTTONS_START -->"
END_MARKER = "<!-- DEAD_BUTTONS_END -->"
CURRENT_FILE_RE = re.compile(r"<!--\s*dead-buttons-file:\s*(.+?)\s*-->")

README_PATH = Path(__file__).resolve().parent.parent / "README.md"


def fetch_json(url: str, use_github_token: bool = False) -> object:
    headers = {"User-Agent": "roscoe-sincero-sys-readme-updater"}
    if use_github_token:
        headers["Accept"] = "application/vnd.github+json"
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        if token:
            headers["Authorization"] = f"Bearer {token}"

    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def list_mp4_filenames() -> list[str]:
    entries = fetch_json(ASSETS_API_URL, use_github_token=True)
    if not isinstance(entries, list):
        raise RuntimeError(f"Unexpected response from {ASSETS_API_URL}")

    mp4s = [
        entry["name"]
        for entry in entries
        if isinstance(entry, dict)
        and entry.get("type") == "file"
        and str(entry.get("name", "")).lower().endswith(".mp4")
    ]
    if not mp4s:
        raise RuntimeError("No .mp4 files found in Dead Buttons Theater Assets/")
    return sorted(mp4s)


def fetch_episode_metadata() -> dict[str, dict]:
    try:
        payload = fetch_json(EPISODES_JSON_URL)
    except Exception as exc:
        print(f"Warning: could not fetch episodes.json ({exc}); using filenames only.", file=sys.stderr)
        return {}

    episodes = payload.get("episodes", []) if isinstance(payload, dict) else []
    by_filename: dict[str, dict] = {}
    for ep in episodes:
        video_path = ep.get("video", "")
        if video_path:
            by_filename[Path(video_path).name.lower()] = ep
    return by_filename


def fallback_title(filename: str) -> str:
    stem = Path(filename).stem
    stem = re.sub(r"^Dead_Buttons_\d+_", "", stem)
    stem = re.sub(r"^Dead_Buttons_", "", stem)
    return stem.replace("_", " ").strip() or filename


def format_utc_timestamp(dt: datetime) -> str:
    day = dt.day
    return f"{dt.strftime('%b')} {day}, {dt.year} at {dt.strftime('%H:%M')} UTC"


def render_block(filename: str, ep: dict | None, updated_at: datetime) -> str:
    encoded_file = urllib.parse.quote(filename)
    mp4_url = f"{RAW_BASE_URL}/Assets/{encoded_file}"
    timestamp = format_utc_timestamp(updated_at)

    if ep and ep.get("id"):
        ep_id = urllib.parse.quote(str(ep["id"]))
        watch_url = f"{LIVE_SITE_URL}?ep={ep_id}"
        badge = str(ep.get("badge") or "").strip()
        title = str(ep.get("title") or fallback_title(filename)).strip()
        label = f"{badge} — {title}" if badge else title
        duration = str(ep.get("duration") or "").strip()
        tagline = str(ep.get("tagline") or "").strip()
        poster_rel = str(ep.get("poster") or "").lstrip("/")
        poster_url = f"{LIVE_SITE_URL}{poster_rel}" if poster_rel else ""
    else:
        watch_url = LIVE_SITE_URL
        label = fallback_title(filename)
        duration = ""
        tagline = ""
        poster_url = ""

    esc_label = html.escape(label, quote=True)
    esc_watch_url = html.escape(watch_url, quote=True)
    esc_mp4_url = html.escape(mp4_url, quote=True)

    lines = [
        START_MARKER,
        f"<!-- dead-buttons-file: {filename} -->",
        '<p align="center">',
    ]

    if poster_url:
        esc_poster_url = html.escape(poster_url, quote=True)
        lines.extend(
            [
                f'  <a href="{esc_watch_url}">',
                f'    <img src="{esc_poster_url}" alt="Watch {esc_label} on Dead Buttons Theater" width="720">',
                "  </a>",
                "  <br>",
            ]
        )

    duration_part = f" ({html.escape(duration)})" if duration else ""
    lines.append(
        f'  <b>▶ <a href="{esc_watch_url}">{esc_label}</a></b>{duration_part} · '
        f'<a href="{esc_mp4_url}">Direct MP4</a>'
    )

    if tagline:
        lines.append("  <br>")
        lines.append(f"  <i>{html.escape(tagline, quote=False)}</i>")

    lines.extend(
        [
            "  <br>",
            f"  <sub>🎲 Random episode updated: {timestamp}</sub>",
            "</p>",
            END_MARKER,
        ]
    )
    return "\n".join(lines)


def update_readme() -> str:
    raw_bytes = README_PATH.read_bytes()
    newline = "\r\n" if b"\r\n" in raw_bytes else "\n"
    content = raw_bytes.decode("utf-8").replace("\r\n", "\n")

    start_idx = content.find(START_MARKER)
    end_idx = content.find(END_MARKER)
    if start_idx == -1 or end_idx == -1 or end_idx < start_idx:
        raise RuntimeError(
            f"Could not find {START_MARKER} ... {END_MARKER} markers in {README_PATH}"
        )

    current_block = content[start_idx : end_idx + len(END_MARKER)]
    match = CURRENT_FILE_RE.search(current_block)
    current_file = match.group(1).strip() if match else None

    mp4_files = list_mp4_filenames()
    candidates = [f for f in mp4_files if f != current_file] if len(mp4_files) > 1 else mp4_files
    chosen = random.choice(candidates)

    metadata = fetch_episode_metadata()
    ep = metadata.get(chosen.lower())
    now_utc = datetime.now(timezone.utc)
    new_block = render_block(chosen, ep, now_utc)

    updated_content = (
        content[:start_idx] + new_block + content[end_idx + len(END_MARKER) :]
    )
    README_PATH.write_bytes(updated_content.replace("\n", newline).encode("utf-8"))
    return chosen


def main() -> int:
    chosen = update_readme()
    print(f"Updated README.md with random episode: {chosen}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
