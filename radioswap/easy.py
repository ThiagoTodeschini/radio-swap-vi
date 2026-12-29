"""The whole swap in one call, for the window (app.py): songs into audio.rpf, names, titles and logo
through the RadioSwap mod (mod/), several stations side by side, and undo.

State: <runner>/mods/RadioSwap/state.json {"game", "stations": {slug: {name, titles, logo, slots}}}.
The text blocks are always made again from the original data.rpf with every swapped station in them.
"""
import concurrent.futures
import glob
import hashlib
import io
import itertools
import json
import math
import os
import random
import re
import shutil
import struct
import tempfile
import zlib

from . import awc, logo, plan as planner, texts
from .lang import _
from .cli import BACKUP, data, stations

RUNNERS = ("vodka.exe", "vodka-continued.exe", "victory-amd.exe", "victory.exe", "darner.exe", "bogdy.exe", "larp.exe")


# Club mixes: one long stream per part, with the crowd and the room in layers of their own (kept).
CLUBS = (
    dict(slug="club_vault", name="BOATE: The Vault (e a rádio secreta dela)", parts=("0x15034a000",)),
    dict(slug="club_bodega", name="BOATE: set do Bodega the DJ (Vice City Rap Radio)",
         parts=("0x132fbb000", "0x1364c0000", "0x136b58000", "0x13a763000")),
)


class Problem(Exception):
    """Something the user can act on; the text is shown as it is."""


# -- folders ------------------------------------------------------------------------------------

def runner_dir(path):
    """The folder with the port's program, from that folder or a file in it."""
    d = path if os.path.isdir(path) else os.path.dirname(path)
    if not any(os.path.isfile(os.path.join(d, r)) for r in RUNNERS):
        raise Problem(_("Não achei o port nessa pasta. Escolha a pasta onde fica o programa dele (vodka.exe, victory-amd.exe, darner.exe...)."))
    return d


def game_of(runner):
    """The game folder saved by the VODKA launcher, if it is there."""
    for base in (runner, os.path.join(os.environ.get("LOCALAPPDATA", ""), "vodka"),
                 os.path.join(os.environ.get("APPDATA", ""), "vodka")):
        try:
            with open(os.path.join(base, "launcher-config.json"), encoding="utf-8") as f:
                paths = json.load(f).get("paths", {})
        except (OSError, ValueError, AttributeError):
            continue
        for k, v in paths.items():
            if k.replace("_", "").lower() == "gamedir" and v and os.path.isfile(os.path.join(v, "audio.rpf")):
                return v
    return None


def check_game(game):
    audio, drpf = os.path.join(game, "audio.rpf"), os.path.join(game, "data.rpf")
    if not os.path.isfile(audio) or not os.path.isfile(drpf):
        raise Problem(_("Essa não é a pasta do jogo: faltam o audio.rpf e o data.rpf."))
    if os.path.getsize(audio) != data("leonida_index.json")["audioRpfSize"] \
            or os.path.getsize(drpf) != data("texts_1.0.2.1.json")["data_rpf_size"]:
        raise Problem(_("Essa versão do jogo não é a 1.0.2.1 (Xbox Series). Só ela é suportada."))
    return audio


def need_closed(audio):
    try:
        with open(audio, "r+b"):
            pass
    except PermissionError:
        raise Problem(_("Feche o jogo antes de continuar. Se ele já está fechado, o audio.rpf está como somente leitura: tire essa opção nas Propriedades do arquivo.")) from None


def usable_stations(audio):
    """[{slug, name, slots, can_name, can_logo}] of the stations with room for songs."""
    logos, names, out = data("logos_1.0.2.1.json"), data("station_names_labels.json"), []
    for st in stations():
        slots = []
        for s in st["songs"]:
            c = awc.Container(audio, int(s["src"], 16))
            if c.compatible():
                slots.append(dict(src=s["src"], trackid=s["trackid"], seconds=round(c.seconds(), 2)))
        if len(slots) >= 3:
            lb = names.get(st["slug"], {}).get("labels", [])
            lg = logos.get(st["slug"], {})
            out.append(dict(slug=st["slug"], name=st["name"], slots=slots, can_name=len(lb) in (1, 2),
                            can_logo=bool(lg.get("supported"))))
    out.sort(key=lambda s: s["name"].lower())
    for c in CLUBS:
        slots = [dict(src=p, trackid=None, seconds=round(awc.streams_seconds(audio, int(p, 16)), 2)) for p in c["parts"]]
        out.append(dict(slug=c["slug"], name=_(c["name"]), slots=slots, can_name=False, can_logo=False, club=True))
    return out


# -- songs --------------------------------------------------------------------------------------

def read_songs(ffmpeg, paths, progress=lambda i, n, t: None):
    files = []
    for p in paths:
        files += planner.songs_in(p) if os.path.isdir(p) else [p] if p.lower().endswith(planner.AUDIO) else []
    files = list(dict.fromkeys(os.path.abspath(f) for f in files))

    def one(f):
        try:
            length, title, artist = planner.probe(ffmpeg, f)
        except (ValueError, OSError):
            return None
        stem = re.sub(r"^\d+\s*[.\-_]\s*", "", os.path.splitext(os.path.basename(f))[0]).replace("_", " ")
        if not title and " - " in stem:
            a, title = stem.split(" - ", 1)
            artist = artist or a
        return dict(file=f, start=0.0, length=round(length, 2), title=planner.clean_title(title or stem),
                    artist=(artist or "").strip()) if length >= 10 else None

    out = []
    with concurrent.futures.ThreadPoolExecutor(min(6, os.cpu_count() or 2)) as ex:
        for i, s in enumerate(ex.map(one, files)):
            progress(i + 1, len(files), os.path.basename(files[i]))
            if s:
                out.append(s)
    return out


def fit(slots, songs, seed=5):
    """[[song indexes] per slot]: every slot gets music, up to three songs in a long one, songs repeat
    when they are few, and as little silence, cutting and leaving out as possible."""
    n, rnd, combos = len(songs), random.Random(seed), []
    ln = [s["length"] for s in songs]
    deep = 3 if n <= 35 else 2 if n <= 250 else 1
    for s in slots:
        c = []
        for r in range(1, deep + 1):
            for ids in itertools.combinations(range(n), r):
                d = s["seconds"] - sum(ln[i] for i in ids) - planner.GAP * (r - 1)
                if d < -12 and r > 1:
                    continue
                cost = max(0.0, d - 6) if d >= 0 else 3 + min(-d, 60) * 1.5 + max(0.0, -d - 60) * 0.2
                c.append((cost + (r - 1) * 2, ids))
        c.sort()
        combos.append(c[:1500])

    def use(v):
        return 250 if v == 0 else 0 if v == 1 else 5 * (v - 1) ** 2 if v < 4 else 90 * (v - 2)

    best = None
    for _round in range(3):
        g, cnt = [rnd.choice(c[:200]) for c in combos], [0] * n
        for _key, ids in g:
            for i in ids:
                cnt[i] += 1
        cur, rounds = sum(x[0] for x in g) + sum(map(use, cnt)), 120000
        for it in range(rounds):
            t = 60 * (1 - it / rounds) ** 2 + .05
            j = rnd.randrange(len(slots))
            old, new = g[j], rnd.choice(combos[j][:rnd.choice((30, 200, 1500))])
            hit = set(old[1]) | set(new[1])
            before = sum(use(cnt[i]) for i in hit)
            for i in old[1]:
                cnt[i] -= 1
            for i in new[1]:
                cnt[i] += 1
            delta = new[0] - old[0] + sum(use(cnt[i]) for i in hit) - before
            if delta <= 0 or rnd.random() < math.exp(-delta / t):
                g[j], cur = new, cur + delta
            else:
                for i in new[1]:
                    cnt[i] -= 1
                for i in old[1]:
                    cnt[i] += 1
            if best is None or cur < best[0] - 1e-9:
                best = (cur, [list(x[1]) for x in g])
    for ids in best[1]:
        rnd.shuffle(ids)
    return best[1]


def spread(slots, songs, seed=5):
    """Songs in a random order dealt over a club's parts, each part taking what fills it, songs starting
    over when they run out. [[song indexes] per slot]"""
    order = list(range(len(songs)))
    random.Random(seed).shuffle(order)
    out, at = [], 0
    for s in slots:
        ids, left = [], s["seconds"] + 4
        while left > 0:
            ids.append(order[at % len(order)])
            left -= max(1.0, songs[ids[-1]]["length"] - 4)
            at += 1
        out.append(ids)
    return out


def encode_slot(ffmpeg, audio, slot, songs, tmp, progress=lambda s: None):
    """The slot's container with these songs in it."""
    c = awc.Container(audio, int(slot["src"], 16))
    sec = c.seconds()
    if c.channels > 1:
        if not c.club():
            raise Problem(_("O áudio dessa boate não é o esperado."))
        return bytes(c.data), awc.fill(c, awc.mix_packets(ffmpeg, songs, sec, progress=progress))
    if len(songs) == 1:
        s = songs[0]
        pk = awc.opus_packets(ffmpeg, s["file"], sec, 0.0, min(s["length"], sec), fade=s["length"] > sec - .05)
    else:
        wav = os.path.join(tmp, slot["src"] + ".wav")
        planner.render_pair(ffmpeg, songs, wav)
        total = sum(s["length"] for s in songs) + planner.GAP * (len(songs) - 1)
        pk = awc.opus_packets(ffmpeg, wav, sec, 0.0, min(total, sec), fade=total > sec - .05)
        os.remove(wav)
    return bytes(c.data), awc.fill(c, pk)


# -- names, titles, logo --------------------------------------------------------------------------

def mod_dir(runner):
    return os.path.join(runner, "mods", "RadioSwap")


def load_state(runner):
    try:
        with open(os.path.join(mod_dir(runner), "state.json"), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return dict(stations={})


def _atomic(path, b):
    with open(path + ".tmp", "wb") as f:
        f.write(b)
    os.replace(path + ".tmp", path)


def _rewrite(f, chunks, want, gone):
    """texts.rewrite, with the longest texts shortened until the table holds them."""
    for limit in (200, 60, 48, 40, 34, 28, 24, 20, 16, 12, 8):
        cut = {k: v if len(v) <= limit else v[:limit - 1].rstrip() + "…" for k, v in want.items()}
        skip = []
        try:
            return texts.rewrite(f, chunks, cut, skip, gone), limit, skip
        except texts.Full:
            continue
    raise Problem(_("Os títulos não cabem no espaço do jogo. Encurte os nomes das músicas."))


# Raised when blocks written by older versions must be made again. 2: 0.3.0 and older left the second index
# of some languages' names (texts._forms) pointing at the wrong texts: characters and cars got random names.
# 3: the mod learned the native engines, and the names go into the table of the Real Car Logos mod if it is there.
TEXTS = 3


def car_names(runner):
    """{offset in data.rpf: zlib stream} of the names' tables as the Real Car Logos mod (carswap.dll) gives them to
    the game: the same tables, larger. (Layout of a .carpatch: carswap.c of that mod.)"""
    out, mods = {}, os.path.join(runner, "mods")
    if not os.path.isfile(os.path.join(mods, "carswap.dll")):
        return out
    for path in sorted(glob.glob(os.path.join(glob.escape(mods), "carswap", "noms_*.carpatch"))):
        with open(path, "rb") as f:
            b = f.read()
        if b[:8] != b"CARPATCH":
            continue
        at = 32
        for _i in range(struct.unpack_from("<I", b, 16)[0]):
            off, old, new, starts, _z = struct.unpack_from("<QQQII", b, at)
            at += 32 + 8 * starts + old
            if starts:  # an entry of the archive: 16 bytes, then its stream
                out[off + 16] = b[at + 16:at + new]
            at += new
    return out


class _With:
    """A file with other bytes at some places, for reads that start there."""

    def __init__(self, f, other):
        self.f, self.other = f, other

    def seek(self, at):
        self.now = io.BytesIO(self.other[at]) if at in self.other else self.f
        if self.now is self.f:
            self.f.seek(at)

    def read(self, n):
        return self.now.read(n)


def outdated(runner):
    state = load_state(runner)
    return bool(state["stations"]) and (state.get("texts", 1) < TEXTS or state.get("cars", []) != sorted(car_names(runner)))


def repair(runner, progress=lambda i, n, t: None):
    """Makes the blocks of the installed stations again. The songs in audio.rpf are not touched."""
    state = load_state(runner)
    need_closed(check_game(state["game"]))
    return build_extras(runner, state["game"], state, progress)


def build_extras(runner, game, state, progress=lambda i, n, t: None):
    """Writes the mod and its blocks for every station in `state`. Returns notes for the user."""
    d, notes = mod_dir(runner), []
    os.makedirs(d, exist_ok=True)
    titles, names, labels, blocks, kept = {}, {}, data("station_names_labels.json"), {}, set()
    for slug, st in state["stations"].items():
        for track, (title, artist) in st["titles"].items():
            titles[texts.joaat(track + "S")], titles[texts.joaat(track + "A")] = title, artist
        lb = labels.get(slug, {}).get("labels", [])
        if st.get("name") and len(lb) in (1, 2):
            names.update({int(x, 16): st["name"] for x in lb})
    tables, shortest, cars = data("texts_1.0.2.1.json")["languages"], 200, car_names(runner)
    with open(os.path.join(game, "data.rpf"), "rb") as rpf:
        f = _With(rpf, cars)
        for i, t in enumerate(tables.values()):
            progress(i, len(tables), _("Gravando nomes e títulos"))
            for which, want in (("titles", titles), ("global", names)):
                if want:
                    chunks, gone = t[which], frozenset()
                    if chunks[0][0] in cars:  # one stream there, whatever the original had
                        gone = texts.words(rpf, chunks)
                        chunks = [(chunks[0][0], len(zlib.decompressobj().decompress(cars[chunks[0][0]])))]
                    new, limit, skip = _rewrite(f, chunks, want, gone)
                    kept |= set(skip) if which == "titles" else set()
                    shortest = min(shortest, limit)
                    blocks.update({f"data.rpf@{o}": b for o, b in new.items()})
    if shortest < 200:
        notes.append(_("Alguns títulos foram encurtados para {n} letras, o que cabe no jogo.", n=shortest))
    kept = sum(texts.joaat(track + "S") in kept for st in state["stations"].values() for track in st["titles"])
    if kept:
        notes.append(_("{n} espaço(s) tocam a sua música, mas continuam com o título original: o jogo não deixa trocar.", n=kept))
    store = None
    for slug, st in state["stations"].items():
        if st.get("logo"):
            from PIL import Image
            store = store or logo.Store(os.path.join(game, "data", "ttdb", "ui", "ttdb_ui.ttpf"))
            tex = store.textures[data("logos_1.0.2.1.json")[slug]["texture"]]
            with Image.open(os.path.join(d, st["logo"])) as im:
                off, b = logo.replacement(store, tex, im)
            blocks[f"ttdb_ui.ttpf@{off}"] = b
    for name, b in blocks.items():
        _atomic(os.path.join(d, name + ".rsz"), struct.pack("<I", len(b)) + zlib.compress(b, 6))
    for old in os.listdir(d):
        if old.endswith(".rsz") and old[:-4] not in blocks:
            os.remove(os.path.join(d, old))
    dll = os.path.join(os.path.dirname(os.path.abspath(__file__)), "RadioSwap.dll")
    if blocks:
        shutil.copyfile(dll, os.path.join(runner, "mods", "RadioSwap.dll"))
    elif os.path.exists(os.path.join(runner, "mods", "RadioSwap.dll")):
        os.remove(os.path.join(runner, "mods", "RadioSwap.dll"))
    state["texts"], state["cars"] = TEXTS, sorted(cars)
    _atomic(os.path.join(d, "state.json"), json.dumps(state, ensure_ascii=False, indent=1).encode())
    return notes


# -- install and undo -------------------------------------------------------------------------------

def _manifest(game):
    path = os.path.join(game, BACKUP, "manifest.json")
    try:
        with open(path, encoding="utf-8") as f:
            return path, json.load(f)
    except FileNotFoundError:
        return path, {}


def install(ffmpeg, runner, game, station, songs, name=None, logo_file=None, progress=lambda i, n, t: None):
    """Puts `songs` on `station`. Nothing in the game is touched until every song is ready."""
    audio = check_game(game)
    need_closed(audio)
    if not songs:
        raise Problem(_("Adicione pelo menos uma música."))
    state = load_state(runner)
    if state["stations"] and os.path.normcase(state.get("game", game)) != os.path.normcase(game):
        raise Problem(_("Esse port já tem rádios trocadas em outra pasta do jogo. Desfaça lá primeiro."))
    slots = station["slots"]
    progress(0, len(slots), _("Encaixando as músicas"))
    club = bool(station.get("club"))
    if club:
        songs = [s for s in songs if s["length"] >= 30]
        if not songs:
            raise Problem(_("Para a boate, use músicas de pelo menos 30 segundos."))
    grid = spread(slots, songs) if club else fit(slots, songs)
    tmp = tempfile.mkdtemp(prefix="radioswap_")
    try:
        path, manifest = _manifest(game)
        bdir = os.path.dirname(path)
        os.makedirs(bdir, exist_ok=True)
        if shutil.disk_usage(bdir).free < 1 << 30 or shutil.disk_usage(tmp).free < 2 << 30:
            raise Problem(_("Falta espaço em disco: deixe pelo menos 2 GB livres."))

        def one(j):
            old, new = encode_slot(ffmpeg, audio, slots[j], [songs[i] for i in grid[j]], tmp,
                                   (lambda s: progress(int(s), int(slots[0]["seconds"]), _("Montando a mixagem, em segundos")))
                                   if len(slots) == 1 else lambda s: None)
            with open(os.path.join(tmp, slots[j]["src"]), "wb") as f:
                f.write(new)
            return j, old

        with concurrent.futures.ThreadPoolExecutor(max(1, min(6, (os.cpu_count() or 2) // 2))) as ex:
            jobs = [ex.submit(one, j) for j in range(len(slots))]
            try:
                for done, job in enumerate(concurrent.futures.as_completed(jobs)):
                    j, old = job.result()
                    src = slots[j]["src"]
                    if src not in manifest:  # the first bytes seen are the originals
                        _atomic(os.path.join(bdir, src + ".bin"), old)
                        manifest[src] = dict(size=len(old), sha256=hashlib.sha256(old).hexdigest())
                        _atomic(path, json.dumps(manifest, indent=1).encode())
                    progress(done + 1, len(slots), _("Convertendo: ") + songs[grid[j][0]]["title"])
            except BaseException:
                ex.shutdown(cancel_futures=True)
                raise
        need_closed(audio)
        st = dict(name=(name or "").strip() if station["can_name"] else "", logo=None,
                  slots=[s["src"] for s in slots], titles={})
        for s, ids in [] if club else zip(slots, grid):
            artists = list(dict.fromkeys(songs[i]["artist"].upper() for i in ids if songs[i]["artist"]))
            st["titles"][str(s["trackid"])] = [" / ".join(songs[i]["title"] for i in ids),
                                             " / ".join(artists) or st["name"] or station["name"]]
        if logo_file and station["can_logo"]:
            from PIL import Image
            os.makedirs(mod_dir(runner), exist_ok=True)
            st["logo"] = station["slug"] + ".png"
            with Image.open(logo_file) as im:
                square(im).save(os.path.join(mod_dir(runner), st["logo"]))
        elif station["can_logo"]:
            st["logo"] = state["stations"].get(station["slug"], {}).get("logo")
        state["game"] = game
        state["stations"][station["slug"]] = st
        notes = build_extras(runner, game, state, progress)
        if club:
            notes = []
        progress(0, 1, _("Gravando as músicas no jogo"))
        with open(audio, "r+b") as f:
            for s in slots:
                with open(os.path.join(tmp, s["src"]), "rb") as n:
                    new = n.read()
                f.seek(int(s["src"], 16))
                f.write(new)
            f.flush()
            os.fsync(f.fileno())
            for s in slots:
                with open(os.path.join(tmp, s["src"]), "rb") as n:
                    new = n.read()
                f.seek(int(s["src"], 16))
                if f.read(len(new)) != new:
                    raise Problem(_("O audio.rpf não gravou certo. Verifique o disco e clique em Desfazer."))
        left = len(songs) - len({i for g in grid for i in g})
        if left:
            notes.append(_("{n} música(s) ficaram de fora por falta de espaço.", n=left))
        return notes
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def undo(runner, game, slug=None):
    """Puts back one station (or all): songs from the backup, names and logo by dropping the blocks."""
    audio = check_game(game)
    need_closed(audio)
    state = load_state(runner)
    path, manifest = _manifest(game)
    slots = state["stations"][slug]["slots"] if slug else list(manifest)
    old = {}
    for s in slots:  # all checked before the first write
        if s in manifest:
            with open(os.path.join(os.path.dirname(path), s + ".bin"), "rb") as f:
                old[s] = f.read()
            if hashlib.sha256(old[s]).hexdigest() != manifest[s]["sha256"]:
                raise Problem(_("O backup está danificado. Nada foi mudado."))
    with open(audio, "r+b") as f:
        for s, b in old.items():
            f.seek(int(s, 16))
            f.write(b)
        f.flush()
        os.fsync(f.fileno())
    if slug:
        state["stations"].pop(slug)
    else:
        state["stations"] = {}
    build_extras(runner, game, state)
    return len(old)


def square(im, side=256):
    from PIL import Image
    im = im.convert("RGB")
    s = min(im.size)
    x, y = (im.width - s) // 2, (im.height - s) // 2
    return im.crop((x, y, x + s, y + s)).resize((side, side), Image.LANCZOS)
