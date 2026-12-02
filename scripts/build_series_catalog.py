#!/usr/bin/env python3
"""Build a lightweight series index and one JSON file per series from M3U files."""
import json
import html
import re
import shutil
import unicodedata
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "catalog"
SERIES_OUT = OUT / "series"
M3U_FILES = [ROOT / f"series{i}.m3u" for i in range(1, 6)]
ATTR_RE = re.compile(r'([A-Za-z0-9_-]+)="([^"]*)"')
SE_RE = re.compile(r'\s*[-–—:]?\s*S(\d{1,2})\s*E(\d{1,3})\b', re.I)
LANG_RE = re.compile(r'\s*\((leg|legendado|dub|dublado|dual|original)\)\s*$', re.I)

def slugify(value):
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    value = re.sub(r"[^a-zA-Z0-9]+", "-", value.lower()).strip("-")
    return value or "serie-sem-nome"

def language_for(label, url):
    text = (label + " " + url).lower()
    if re.search(r"\b(dub|dublado)\b|lang=dub", text):
        return "Dublado"
    if re.search(r"\b(leg|legendado)\b|lang=leg", text):
        return "Legendado"
    if re.search(r"\bdual\b", text):
        return "Dual Áudio"
    return "Não informado"

def parse_m3u(path, grouped):
    lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    pending = None
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#EXTINF:"):
            pending = line
            continue
        if line.startswith("#") or pending is None:
            continue
        url = line
        ext = pending
        pending = None
        comma = ext.find(",")
        display = ext[comma + 1:].strip() if comma >= 0 else ""
        attrs = dict(ATTR_RE.findall(ext))
        raw_name = html.unescape((attrs.get("tvg-name") or display).strip())
        if not raw_name:
            continue
        match = SE_RE.search(raw_name) or SE_RE.search(display)
        if match:
            series_name = raw_name[:match.start()].strip(" -–—:|")
            season, episode = int(match.group(1)), int(match.group(2))
        else:
            series_name, season, episode = raw_name, 0, 0
        lang_match = LANG_RE.search(series_name)
        if lang_match:
            series_name = series_name[:lang_match.start()].strip()
        series_name = re.sub(r"\s+", " ", series_name).strip()
        if not series_name:
            continue
        key = slugify(series_name)
        record = grouped.setdefault(key, {
            "id": key, "title": series_name, "poster": attrs.get("tvg-logo", ""),
            "seasons": defaultdict(dict), "source_files": set()
        })
        if not record["poster"] and attrs.get("tvg-logo"):
            record["poster"] = attrs["tvg-logo"]
        record["source_files"].add(path.name)
        ep_key = str(episode)
        season_map = record["seasons"][str(season)]
        ep = season_map.setdefault(ep_key, {"number": episode, "sources": []})
        source = {"language": language_for(raw_name, url), "url": url}
        if not any(s["url"] == url for s in ep["sources"]):
            ep["sources"].append(source)

def main():
    missing = [p.name for p in M3U_FILES if not p.is_file()]
    if missing:
        raise SystemExit("Arquivos M3U ausentes: " + ", ".join(missing))
    grouped = {}
    for path in M3U_FILES:
        print(f"Lendo {path.name} ({path.stat().st_size:,} bytes)")
        parse_m3u(path, grouped)
    if not grouped:
        raise SystemExit("Nenhuma série foi encontrada; catálogo não será substituído.")
    if SERIES_OUT.exists():
        shutil.rmtree(SERIES_OUT)
    SERIES_OUT.mkdir(parents=True, exist_ok=True)
    index = []
    total_episodes = 0
    total_sources = 0
    for key, record in sorted(grouped.items(), key=lambda item: item[1]["title"].casefold()):
        seasons = []
        series_episode_count = 0
        for season_num, episodes_map in sorted(record["seasons"].items(), key=lambda item: int(item[0])):
            episodes = []
            for _, ep in sorted(episodes_map.items(), key=lambda item: int(item[0])):
                ep["sources"].sort(key=lambda s: s["language"])
                episodes.append(ep)
                total_sources += len(ep["sources"])
            seasons.append({"number": int(season_num), "episodes": episodes})
            series_episode_count += len(episodes)
        payload = {
            "id": key, "title": record["title"], "poster": record["poster"],
            "season_count": len([s for s in seasons if s["number"] > 0]),
            "episode_count": series_episode_count, "seasons": seasons
        }
        (SERIES_OUT / f"{key}.json").write_text(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n",
            encoding="utf-8"
        )
        total_episodes += series_episode_count
        index.append({
            "id": key, "title": record["title"], "poster": record["poster"],
            "season_count": payload["season_count"], "episode_count": series_episode_count,
            "data": f"series/{key}.json"
        })
    OUT.mkdir(parents=True, exist_ok=True)
    summary = {
        "version": 1, "series_count": len(index), "episode_count": total_episodes,
        "source_count": total_sources, "series": index
    }
    (OUT / "series-index.json").write_text(
        json.dumps(summary, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8"
    )
    print(f"Catálogo gerado: {len(index)} séries, {total_episodes} episódios, {total_sources} fontes.")
if __name__ == "__main__":
    main()
