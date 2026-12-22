#!/usr/bin/env python3
"""Regenerate manifest + catalog files from shows.json using Cinemeta.

Shows whose metadata can't be fetched keep their previous catalog entry,
so a Cinemeta hiccup never drops a show from the list.
"""
import json, os, re, subprocess, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GENRES = ["Panel", "Quiz & Game Shows", "Challenge", "Chat & Entertainment", "Stand-up", "Specials", "Classic", "Celebrity"]
CAT_ID = "ukcomedy"
NAME = "UK Comedy & Game Shows"
CATALOG = os.path.join(ROOT, "catalog", "series")
BLURBS = {
    "Panel": "Comedians trading jokes about the news and each other.",
    "Quiz & Game Shows": "The Chase, Millionaire, QI, Only Connect and the rest.",
    "Challenge": "Taskmaster, Last One Laughing, Battle in the Box and other comedy games.",
    "Chat & Entertainment": "Chat shows and light entertainment fronted by comedians.",
    "Stand-up": "Stand-up showcases and live comedy.",
    "Specials": "One-off formats like the Big Fat Quiz.",
    "Classic": "The older shows, in one place.",
    "Celebrity": "Celebrity reality competitions, from I'm a Celebrity to The Masked Singer.",
}

def update_readme(entries):
    """Keep the show counts in README.md in step with the catalog."""
    path = os.path.join(ROOT, "README.md")
    text = open(path).read()
    rows = ["| Genre | Shows | |", "| --- | ---: | --- |"]
    for g in [g for g in GENRES if any(g in gs for _, gs in entries)]:
        rows.append(f"| {g} | {sum(1 for _, gs in entries if g in gs)} | {BLURBS[g]} |")
    text = re.sub(r"<!-- total -->.*?<!-- /total -->", f"<!-- total -->{len(entries)}<!-- /total -->", text)
    text = re.sub(r"<!-- genres -->.*?<!-- /genres -->", lambda _: "<!-- genres -->\n" + "\n".join(rows) + "\n<!-- /genres -->", text, flags=re.S)
    open(path, "w").write(text)

def meta(i):
    u = f"https://v3-cinemeta.strem.io/meta/series/{i}.json"
    for _ in range(3):
        r = subprocess.run(["curl", "-sL", "--max-time", "30", u], capture_output=True, text=True).stdout
        try:
            return json.loads(r)["meta"]
        except Exception:
            time.sleep(3)
    return None

LATEST_FILE = os.path.join(ROOT, "latest.json")

# Christmas genre, 15 November to 6 January: one tile per show ("ukcgxmas" + IMDb id) opening this addon's own show page that
# lists only that show's Christmas episodes, with Cinemeta's episode ids so streams still resolve. Same rules as uk-tv-list.
XMAS = re.compile(r"(?<!jarred )christmas|xmas|festive", re.I)  # Jarred Christmas is a comedian
XMAS_ID = "ukcgxmas"

def in_season():
    t = time.gmtime()
    return (t.tm_mon == 11 and t.tm_mday >= 15) or t.tm_mon == 12 or (t.tm_mon == 1 and t.tm_mday <= 6)

def xmas_episodes(m):
    """Aired episodes named Christmas/Xmas/Festive, or specials (season 0) first shown 24-26 December, oldest first."""
    now = time.strftime("%Y-%m-%d", time.gmtime())
    return sorted((v for v in m.get("videos", []) if v.get("released") and v["released"][:10] <= now and
                   (XMAS.search(v.get("name") or v.get("title") or "") or (v.get("season") == 0 and re.search(r"-12-2[456]", v["released"])))),
                  key=lambda v: v["released"])

def xmas_tile(e, m, eps):
    """Write the show's Christmas page under meta/series/ and return its catalog tile."""
    xid = XMAS_ID + e["id"]
    videos = [{"id": v["id"], "title": v.get("name") or v.get("title") or "", "season": v.get("season"), "episode": v.get("episode"),
               "released": v["released"], "thumbnail": v.get("thumbnail"), "overview": v.get("overview")} for v in eps]
    names = [f"{v['title']} ({v['released'][:4]})" for v in reversed(videos)]
    desc = f"{len(videos)} Christmas episode{'s' if len(videos) > 1 else ''}: {', '.join(names[:6])}{' and more' if len(names) > 6 else ''}."
    os.makedirs(os.path.join(ROOT, "meta", "series"), exist_ok=True)
    json.dump({"meta": {"id": xid, "type": "series", "name": e["name"], "poster": e["poster"], "background": m.get("background"),
                        "releaseInfo": e["releaseInfo"], "description": desc + ("\n\n" + m["description"] if m.get("description") else ""),
                        "videos": videos}}, open(os.path.join(ROOT, "meta", "series", xid + ".json"), "w"))
    return {"id": xid, "type": "series", "name": e["name"], "poster": e["poster"], "releaseInfo": videos[-1]["released"][:4],
            "description": desc, "newest": videos[-1]["released"]}

def latest_aired(m):
    """Date of the most recent episode that has already aired (YYYY-MM-DD), or None."""
    now = time.strftime("%Y-%m-%d", time.gmtime())
    dates = [v["released"][:10] for v in m.get("videos", []) if v.get("released") and v["released"][:10] <= now]
    return max(dates) if dates else None

def end_cap(release_info):
    """For a show that has ended ("2005-2022"), the last day of its end year. Otherwise None."""
    years = re.findall(r"\d{4}", release_info or "")
    if len(years) >= 2 or (years and not re.search(r"[\u2013-]\s*$", release_info or "") and re.search(r"[\u2013-]", release_info or "")):
        return f"{years[-1]}-12-31"
    return None

def fallback_date(release_info):
    """No episode dates: use the end year, or today for a show that is still running."""
    years = re.findall(r"\d{4}", release_info or "")
    if not years:
        return "0000-00-00"
    if re.search(r"\d{4}\s*[\u2013-]\s*$", release_info or ""):
        return time.strftime("%Y-%m-%d", time.gmtime())
    return f"{years[-1]}-12-31"

def previous():
    try:
        return {m["id"]: m for m in json.load(open(os.path.join(CATALOG, CAT_ID + ".json")))["metas"]}
    except Exception:
        return {}

def main():
    blocked = set(json.load(open(os.path.join(ROOT, "blocklist.json"))))
    shows = [s for s in json.load(open(os.path.join(ROOT, "shows.json"))) if s["id"] not in blocked]
    old = previous()
    try:
        dates = json.load(open(LATEST_FILE))
    except Exception:
        dates = {}
    entries, xmas = [], []
    season = in_season()
    for s in shows:
        m = meta(s["id"])
        if m:
            e = {"id": s["id"], "type": "series", "name": m["name"],
                 "releaseInfo": m.get("releaseInfo", ""),
                 "poster": f"https://images.metahub.space/poster/medium/{s['id']}/img"}
            if m.get("imdbRating"):
                e["imdbRating"] = m["imdbRating"]
            d = latest_aired(m) or fallback_date(e["releaseInfo"])
            cap = end_cap(e["releaseInfo"])
            dates[s["id"]] = min(d, cap) if cap else d
            # shortcut: a show whose Cinemeta fetch fails drops out of Christmas for that week's build; fine for a weekly run
            eps = xmas_episodes(m) if season else []
            if eps:
                xmas.append(xmas_tile(e, m, eps))
        elif s["id"] in old:
            print("keeping previous entry for", s["id"])
            e = old[s["id"]]
        else:
            print("skipping (no metadata yet):", s["id"])
            continue
        entries.append((e, s["genres"]))
    # Most recently aired first (latest episode date), then highest rated.
    def order(x):
        return (dates.get(x[0]["id"], "0000-00-00"), float(x[0].get("imdbRating") or 0))
    entries.sort(key=order, reverse=True)
    json.dump({e["id"]: dates[e["id"]] for e, _ in entries if e["id"] in dates}, open(LATEST_FILE, "w"), indent=1, sort_keys=True)
    os.makedirs(os.path.join(CATALOG, CAT_ID), exist_ok=True)
    def dump(path, items):
        with open(path, "w") as f:
            json.dump({"metas": items}, f)
    dump(os.path.join(CATALOG, CAT_ID + ".json"), [e for e, _ in entries])
    live_genres = [g for g in GENRES if any(g in gs for _, gs in entries)]
    for g in GENRES:
        dump(os.path.join(CATALOG, CAT_ID, f"genre={g}.json"), [e for e, gs in entries if g in gs])
    # Christmas goes first in the genre menu, newest Christmas episode first
    xmas.sort(key=lambda t: t["newest"], reverse=True)
    for t in xmas:
        del t["newest"]
    dump(os.path.join(CATALOG, CAT_ID, "genre=Christmas.json"), xmas)
    if xmas:
        live_genres.insert(0, "Christmas")
    mpath = os.path.join(ROOT, "manifest.json")
    version = json.load(open(mpath))["version"] if os.path.exists(mpath) else "1.0.0"
    manifest = {
        "id": "io.github.ukcomedygameshows", "version": version, "name": NAME,
        "description": "Every UK comedy panel show, game show, quiz, chat show and stand-up showcase. No scripted shows, no reality.",
        "logo": "https://hertn.github.io/uk-comedy-game-shows/icon.svg",
        "resources": ["catalog", {"name": "meta", "types": ["series"], "idPrefixes": [XMAS_ID]}], "types": ["series"], "idPrefixes": ["tt"],
        "catalogs": [{"type": "series", "id": CAT_ID, "name": NAME,
                      "extra": [{"name": "genre", "options": live_genres, "isRequired": False}],
                      "genres": live_genres, "extraSupported": ["genre"]}],
    }
    json.dump(manifest, open(mpath, "w"), indent=1)
    update_readme(entries)
    print(len(entries), "shows,", len(xmas), "Christmas tiles")

if __name__ == "__main__":
    main()
