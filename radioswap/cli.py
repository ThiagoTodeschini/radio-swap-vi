"""Radio Swap VI: your own music on GTA VI's radio stations (Xbox Series build 1.0.2.1 on PC ports).

  python -m radioswap stations --game G
  python -m radioswap plan jazz "C:\\Music\\My Album" --game G -o plan.json
  python -m radioswap apply plan.json --game G           (writes into G\\audio.rpf, backs up first)
  python -m radioswap restore --game G
  python -m radioswap extras plan.json --game G --name "My Radio" --logo cover.jpg -o extras
  python -m radioswap listen --game G --slot 0x1b321b000 -o check.ogg
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile

from . import awc, logo, plan as planner, texts

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
BACKUP = "radioswap-backup"


def data(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as f:
        return json.load(f)


def stations():
    idx = data("leonida_index.json")
    names = data("station_names.json")
    out = []
    for st in idx["manifest"]["stations"]:
        out.append(dict(slug=st["slug"], name=names.get(st["slug"]) or st["name"],
                        songs=[dict(src=s["src"], trackid=s.get("trackid"), seconds=s["dur"]) for s in st.get("songs", [])]))
    return out


def find_station(q):
    q = q.lower()
    hits = [s for s in stations() if q == s["slug"].lower() or q in s["name"].lower()]
    if len(hits) != 1:
        raise SystemExit(f"'{q}' matches {len(hits)} stations: {[s['name'] for s in hits][:8]}" if hits else f"no station '{q}' (see: stations)")
    return hits[0]


def game_files(game):
    audio = os.path.join(game, "audio.rpf")
    if not os.path.isfile(audio):
        raise SystemExit(f"no audio.rpf in {game}")
    want = data("leonida_index.json")["audioRpfSize"]
    if os.path.getsize(audio) != want:
        raise SystemExit(f"audio.rpf is {os.path.getsize(audio)} bytes, the supported build's is {want}: other builds are not supported")
    return audio


def find_ffmpeg(given):
    f = given or shutil.which("ffmpeg")
    if not f:
        raise SystemExit("ffmpeg not found: install one built with libopus (gyan.dev 'full' builds are) or pass --ffmpeg")
    return f


def slots_of(audio, st):
    out = []
    for s in st["songs"]:
        c = awc.Container(audio, int(s["src"], 16))
        if c.compatible():
            out.append(dict(src=s["src"], trackid=s["trackid"], seconds=round(c.seconds(), 2)))
    return out


# -- commands -----------------------------------------------------------------------------------

def cmd_stations(a):
    audio = game_files(a.game) if a.game else None
    logos = data("logos_1.0.2.1.json")
    names = data("station_names_labels.json")
    for st in stations():
        n = len(st["songs"])
        ok = len(slots_of(audio, st)) if audio else "?"
        lg = "logo" if logos.get(st["slug"], {}).get("supported") else "-"
        nm = "name" if len(names.get(st["slug"], {}).get("labels", [])) in (1, 2) else "-"
        print(f"{st['slug']}  {st['name'][:28]:28s} {ok}/{n} songs swappable  {nm:4s} {lg}")


def cmd_plan(a):
    audio = game_files(a.game)
    ff = find_ffmpeg(a.ffmpeg)
    st = find_station(a.station)
    slots = slots_of(audio, st)
    files = []
    for m in a.music:
        files += planner.songs_in(m) if os.path.isdir(m) else [m]
    if not files:
        raise SystemExit("no audio files found")
    songs = []
    for f in files:
        length, title, artist = planner.probe(ff, f)
        songs.append(dict(file=os.path.abspath(f), start=0.0, end=None, length=round(length, 2),
                          title=planner.clean_title(title or os.path.splitext(os.path.basename(f))[0]),
                          artist=(artist or "").upper(),
                          priority=2))
        print(f"  {int(length)//60}:{int(length)%60:02d}  {os.path.basename(f)}")
    grid = planner.assign(slots, songs, max_cut=a.max_cut, fill=a.fill)
    assignments = []
    for j, ids in enumerate(grid):
        if ids:
            assignments.append(dict(slot=slots[j]["src"], trackid=slots[j]["trackid"], seconds=slots[j]["seconds"], songs=ids))
    used = {i for x in assignments for i in x["songs"]}
    p = dict(station=st["slug"], station_name=st["name"], max_cut=a.max_cut, songs=songs, assignments=assignments)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(p, f, ensure_ascii=False, indent=1)
    print(f"{st['name']}: {len(used)} of {len(songs)} songs in {len(assignments)} of {len(slots)} slots -> {a.out}")
    left = [songs[i]["title"] for i in range(len(songs)) if i not in used]
    if left:
        print("  left out (no slot long enough; try --fill or a shorter cut with start/end):", left)
    show(p)


def show(p):
    for x in sorted(p["assignments"], key=lambda x: x["seconds"]):
        total = sum(p["songs"][i]["length"] for i in x["songs"]) + planner.GAP * (len(x["songs"]) - 1)
        d = x["seconds"] - total
        note = f"{d:4.0f} s silence" if d >= 0 else f"cut {-d:4.0f} s (fade)"
        names = " / ".join(p["songs"][i]["title"] for i in x["songs"])
        print(f"  {x['slot']} {int(x['seconds'])//60}:{int(x['seconds'])%60:02d}  {names[:60]:60s} {note}")


def backup_dir(a):
    return a.backup or os.path.join(a.game, BACKUP)


def cmd_apply(a):
    audio = game_files(a.game)
    ff = find_ffmpeg(a.ffmpeg)
    with open(a.plan, encoding="utf-8") as f:
        p = json.load(f)
    bdir = backup_dir(a)
    os.makedirs(bdir, exist_ok=True)
    manifest_path = os.path.join(bdir, "manifest.json")
    manifest = json.load(open(manifest_path, encoding="utf-8")) if os.path.exists(manifest_path) else {}
    tmp = tempfile.mkdtemp(prefix="radioswap_")
    for x in p["assignments"]:
        c = awc.Container(audio, int(x["slot"], 16))
        if x["slot"] not in manifest:  # keep the first (original) bytes only
            bpath = os.path.join(bdir, f"{x['slot']}.bin")
            with open(bpath, "wb") as f:
                f.write(c.data)
            manifest[x["slot"]] = dict(size=len(c.data), sha256=hashlib.sha256(c.data).hexdigest())
            with open(manifest_path, "w", encoding="utf-8") as f:
                json.dump(manifest, f, indent=1)
        songs = [dict(p["songs"][i]) for i in x["songs"]]
        for s in songs:
            s.setdefault("start", 0.0)
            s["length"] = s.get("length") or planner.probe(ff, s["file"], s["start"], s.get("end"))[0]
        seconds = c.seconds()
        if len(songs) == 1:
            s = songs[0]
            packets = awc.opus_packets(ff, s["file"], seconds, s["start"], min(s["length"], seconds), fade=s["length"] > seconds - 0.05)
        else:
            wav = os.path.join(tmp, "pair.wav")
            planner.render_pair(ff, songs, wav)
            total = sum(s["length"] for s in songs) + planner.GAP * (len(songs) - 1)
            packets = awc.opus_packets(ff, wav, seconds, 0.0, min(total, seconds), fade=total > seconds - 0.05)
            os.remove(wav)
        new = awc.fill(c, packets)
        with open(audio, "r+b") as f:
            f.seek(c.off)
            if f.read(4) != b"ADAT":
                raise SystemExit(f"{x['slot']}: not a container on disk")
            f.seek(c.off)
            f.write(new)
        print(f"  {x['slot']}: {' / '.join(s['title'] for s in songs)}")
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"done: {len(p['assignments'])} slots written into {audio}; originals in {bdir}")


def cmd_restore(a):
    audio = game_files(a.game)
    bdir = backup_dir(a)
    manifest_path = os.path.join(bdir, "manifest.json")
    if not os.path.exists(manifest_path):
        raise SystemExit(f"no backup in {bdir}")
    manifest = json.load(open(manifest_path, encoding="utf-8"))
    with open(audio, "r+b") as f:
        for slot, m in manifest.items():
            b = open(os.path.join(bdir, f"{slot}.bin"), "rb").read()
            if hashlib.sha256(b).hexdigest() != m["sha256"]:
                raise SystemExit(f"backup of {slot} is damaged; nothing more restored")
            f.seek(int(slot, 16))
            f.write(b)
    print(f"restored {len(manifest)} slots in {audio}")


def cmd_extras(a):
    """Station name, song titles and logo, as stream replacements for the runner."""
    game = a.game
    os.makedirs(a.out, exist_ok=True)
    with open(a.plan, encoding="utf-8") as f:
        p = json.load(f)
    spec = []
    tables = data("texts_1.0.2.1.json")
    drpf = os.path.join(game, "data.rpf")
    if os.path.getsize(drpf) != tables["data_rpf_size"]:
        raise SystemExit("data.rpf is not the supported build's")
    want = {}
    for x in p["assignments"]:
        ss = [p["songs"][i] for i in x["songs"]]
        title = " / ".join(s["title"] for s in ss)
        artists = list(dict.fromkeys(s["artist"] for s in ss if s["artist"]))
        want[texts.joaat(f"{x['trackid']}S")] = title
        want[texts.joaat(f"{x['trackid']}A")] = " / ".join(artists)
    name_want = {}
    if a.name:
        labels = data("station_names_labels.json").get(p["station"], {}).get("labels", [])
        if a.label:
            labels = a.label
        if not labels or len(labels) > 2:
            raise SystemExit("this station's name labels are not known; pass them with --label 0x...")
        name_want = {int(l, 16): a.name for l in labels}
    langs = tables["languages"] if a.languages == "all" else {k: v for k, v in tables["languages"].items() if k in a.languages.split(",")}
    with open(drpf, "rb") as f:
        for lang, t in langs.items():
            for which, w in (("titles", want), ("global", name_want)):
                if not w:
                    continue
                try:
                    changed = texts.rewrite(f, t[which], w)
                except ValueError as e:
                    print(f"  {lang} {which}: skipped ({e})")
                    continue
                for off, b in changed.items():
                    path = os.path.join(a.out, f"data.rpf@{off}.bin")
                    open(path, "wb").write(b)
                    spec.append(f"data.rpf@{off}={os.path.abspath(path)}")
                print(f"  {lang} {which}: {len(changed)} chunk(s)")
    if a.logo:
        from PIL import Image
        info = data("logos_1.0.2.1.json").get(p["station"])
        if not info or not info["supported"]:
            print(f"  logo: not supported for this station ({info and info['why']})")
        else:
            store = logo.Store(os.path.join(game, "data", "ttdb", "ui", "ttdb_ui.ttpf"))
            tex = store.textures[info["texture"]]
            off, b = logo.replacement(store, tex, Image.open(a.logo))
            path = os.path.join(a.out, f"ttdb_ui.ttpf@{off}.bin")
            open(path, "wb").write(b)
            spec.append(f"ttdb_ui.ttpf@{off}={os.path.abspath(path)}")
            logo.decode(b, tex["width"], tex["height"], tex["fmt"]).save(os.path.join(a.out, "logo_preview.png"))
            print(f"  logo: texture {info['texture']} ({tex['width']}x{tex['height']}), preview logo_preview.png")
    line = ";".join(spec)
    with open(os.path.join(a.out, "LARP_REPLACE_STREAMS.txt"), "w", encoding="utf-8") as f:
        f.write(line + "\n")
    print(f"\n{len(spec)} replacement(s). Add to your launcher (append with ';' if you already use it):")
    print(f'set "LARP_REPLACE_STREAMS={line}"')


def cmd_listen(a):
    audio = game_files(a.game)
    c = awc.Container(audio, int(a.slot, 16))
    awc.to_ogg(c, a.out)
    print(f"{a.slot} -> {a.out}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="radioswap", description="Your own music on GTA VI's radio (build 1.0.2.1).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("stations", help="list stations and what can be swapped")
    s.add_argument("--game", help="game folder (with audio.rpf) to count swappable songs")
    s = sub.add_parser("plan", help="fit your songs into a station's slots")
    s.add_argument("station"), s.add_argument("music", nargs="+", help="audio files or folders")
    s.add_argument("--game", required=True), s.add_argument("-o", "--out", default="plan.json")
    s.add_argument("--max-cut", type=float, default=15.0, help="seconds a song may lose at its end (default 15)")
    s.add_argument("--fill", action="store_true", help="put a song in every slot, cutting more where needed")
    s.add_argument("--ffmpeg")
    s = sub.add_parser("apply", help="write the planned songs into audio.rpf (originals backed up)")
    s.add_argument("plan"), s.add_argument("--game", required=True), s.add_argument("--backup"), s.add_argument("--ffmpeg")
    s = sub.add_parser("restore", help="put the original songs back")
    s.add_argument("--game", required=True), s.add_argument("--backup")
    s = sub.add_parser("extras", help="station name, song titles and logo (needs LARP_REPLACE_STREAMS in the runner)")
    s.add_argument("plan"), s.add_argument("--game", required=True), s.add_argument("-o", "--out", default="extras")
    s.add_argument("--name"), s.add_argument("--logo"), s.add_argument("--label", nargs="*")
    s.add_argument("--languages", default="all", help="'all' or archive ids from data/texts_1.0.2.1.json")
    s = sub.add_parser("listen", help="export a slot as Ogg Opus to check it")
    s.add_argument("--game", required=True), s.add_argument("--slot", required=True), s.add_argument("-o", "--out", default="slot.ogg")
    a = ap.parse_args(argv)
    {"stations": cmd_stations, "plan": cmd_plan, "apply": cmd_apply, "restore": cmd_restore,
     "extras": cmd_extras, "listen": cmd_listen}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
