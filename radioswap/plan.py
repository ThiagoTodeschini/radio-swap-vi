"""Which of your songs goes into which of a station's song slots.

Each slot has a fixed length (the game's song it replaces). A song shorter than its slot ends in
silence; a longer one is cut with a 4-second fade. Two short songs can share a long slot. The plan is
found by simulated annealing over: silence left at the end (grows fast after 20 s), seconds cut,
songs left out (by priority) and slots left with the original song.
"""
import math
import os
import random
import re
import subprocess

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
GAP = 1.5  # seconds of silence between two songs in one slot
AUDIO = (".mp3", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".wav", ".wma")


def probe(ffmpeg, path, start=0.0, end=None):
    """(length in seconds without the trailing silence, title tag, artist tag)."""
    args = [ffmpeg, "-hide_banner", "-nostdin", "-nostats", "-ss", str(start)]
    if end:
        args += ["-to", str(end)]
    # -vn: cover art in a file is a video stream, and with -ss it stalls the run ("too many packets")
    args += ["-i", path, "-vn", "-af", "silencedetect=n=-50dB:d=1.5", "-f", "null", "-"]
    t = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       creationflags=NO_WINDOW).stderr
    times = re.findall(r"time=(\d+):(\d+):([\d.]+)", t)
    if not times:
        raise ValueError(f"ffmpeg could not read {path}")
    h, m, s = times[-1]
    total = int(h) * 3600 + int(m) * 60 + float(s)
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", t)]
    ends = re.findall(r"silence_end: ([\d.]+)", t)
    if starts and len(ends) < len(starts):
        total = starts[-1]
    title = re.search(r"^\s+title\s*:\s*(.+)$", t, re.M)
    artist = re.search(r"^\s+artist\s*:\s*(.+)$", t, re.M)
    return total, title.group(1).strip() if title else None, artist.group(1).strip() if artist else None


def clean_title(t):
    """Drops remaster/version/feat. tails, which the radio's text tables have little room for."""
    t = re.sub(r"\s*[-(\[]\s*\d{4}\s+remaster(ed)?(\s+version)?\s*[)\]]?\s*$", "", t, flags=re.I)
    t = re.sub(r"\s*[-(\[]\s*(remaster(ed)?|single version|radio edit|album version)\s*[)\]]?\s*$", "", t, flags=re.I)
    t = re.sub(r"\s*[(\[](feat\.?|ft\.?|with)\s[^)\]]*[)\]]", "", t, flags=re.I)
    return re.sub(r"^\d+\s*[.\-]\s*", "", t).strip()


def songs_in(folder):
    out = []
    for dp, _, files in os.walk(folder):
        for f in sorted(files):
            if f.lower().endswith(AUDIO):
                out.append(os.path.join(dp, f))
    return sorted(out)


def assign(slots, songs, max_cut=15.0, fill=False, iters=300000, seed=7):
    """slots: [{"src", "seconds"}]; songs: [{"length", "priority"}]. Returns [[song indexes] per slot].
    fill=True: keep no original song if any of yours can go there, cutting as much as needed."""
    nS, nF = len(slots), len(songs)
    out_cost = [1e5 if s.get("priority", 2) == 1 else (150 if s.get("priority", 2) == 2 else 80) for s in songs]
    big = 1e6

    def cost(j, ids):
        seg = slots[j]["seconds"]
        if not ids:
            return 2000.0 if fill else 25.0
        d = sum(songs[i]["length"] for i in ids) + GAP * (len(ids) - 1)
        if d > seg:
            cut = d - seg
            if fill and len(ids) == 1:
                return 3.0 * min(cut, 15) + 0.6 * max(0.0, cut - 15)
            return 3.0 * cut if cut <= max_cut else big
        s = seg - d
        return s if s < 20 else 20 + (s - 20) * 2.5

    rnd = random.Random(seed)
    grid = [[] for _ in range(nS)]
    where = [-1] * nF
    for i in sorted(range(nF), key=lambda i: -songs[i]["length"]):
        free = [j for j in range(nS) if not grid[j] and slots[j]["seconds"] >= songs[i]["length"] - max_cut]
        if free:
            j = min(free, key=lambda j: slots[j]["seconds"])
            grid[j].append(i)
            where[i] = j
    sc = [cost(j, grid[j]) for j in range(nS)]
    cur = sum(sc) + sum(out_cost[i] for i in range(nF) if where[i] < 0)
    best = (cur, [list(g) for g in grid], list(where))
    for it in range(iters):
        temp = 200.0 * (1 - it / iters) + 0.05
        i = rnd.randrange(nF)
        a = where[i]
        if rnd.random() < 0.45:
            b = rnd.randrange(-1, nS)
            if b == a or (b >= 0 and len(grid[b]) >= 2):
                continue
            old = (sc[a] if a >= 0 else out_cost[i]) + (sc[b] if b >= 0 else 0)
            if a >= 0:
                grid[a].remove(i)
            if b >= 0:
                grid[b].append(i)
            na = cost(a, grid[a]) if a >= 0 else 0
            nb = cost(b, grid[b]) if b >= 0 else out_cost[i]
            delta = na + nb - old
            if delta <= 0 or rnd.random() < math.exp(-delta / temp):
                if a >= 0:
                    sc[a] = na
                if b >= 0:
                    sc[b] = nb
                where[i] = b
                cur += delta
            else:
                if b >= 0:
                    grid[b].remove(i)
                if a >= 0:
                    grid[a].append(i)
        else:
            k = rnd.randrange(nF)
            b = where[k]
            if k == i or a == b:
                continue
            old = (sc[a] if a >= 0 else out_cost[i]) + (sc[b] if b >= 0 else out_cost[k])
            if a >= 0:
                grid[a].remove(i)
                grid[a].append(k)
            if b >= 0:
                grid[b].remove(k)
                grid[b].append(i)
            na = cost(a, grid[a]) if a >= 0 else out_cost[k]
            nb = cost(b, grid[b]) if b >= 0 else out_cost[i]
            delta = na + nb - old
            if delta <= 0 or rnd.random() < math.exp(-delta / temp):
                if a >= 0:
                    sc[a] = na
                if b >= 0:
                    sc[b] = nb
                where[i], where[k] = b, a
                cur += delta
            else:
                if a >= 0:
                    grid[a].remove(k)
                    grid[a].append(i)
                if b >= 0:
                    grid[b].remove(i)
                    grid[b].append(k)
        if cur < best[0] - 1e-9:
            best = (cur, [list(g) for g in grid], list(where))
    return best[1]


def render_pair(ffmpeg, songs, out_wav):
    """Several songs back to back (each loudness-matched), GAP seconds apart, as one 48 kHz WAV."""
    args = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]
    parts = []
    for i, s in enumerate(songs):
        args += ["-ss", f"{s.get('start', 0):.3f}", "-t", f"{s['length']:.3f}", "-i", s["file"]]
        pad = f",apad=pad_dur={GAP}" if i < len(songs) - 1 else ""  # apad without a length pads forever
        parts.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,loudnorm=I=-14:TP=-1.5:LRA=11,"
                     f"aresample=48000{pad}[a{i}]")
    graph = ";".join(parts) + ";" + "".join(f"[a{i}]" for i in range(len(songs))) + f"concat=n={len(songs)}:v=0:a=1[o]"
    subprocess.run(args + ["-filter_complex", graph, "-map", "[o]", out_wav], check=True,
                   creationflags=NO_WINDOW)
