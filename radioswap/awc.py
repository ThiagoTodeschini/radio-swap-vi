"""Radio songs in audio.rpf: streamed AWC containers holding one Opus stream.

Every song of the supported build is CELT fullband, 20 ms, stereo (TOC byte 0xFC), hard CBR at 320-byte
packets (128 kbps), six packets to a 2 KB page, with about a second of tiny silent packets at the start
and a few small ones at the end. A new song encoded the same way therefore drops in packet for packet:
headers, page tables, sample counts and DJ markers stay exactly as they are, and so does the archive.
Container layout from leonida-radio (runtime/src/awc.rs, GTA V's AWC plus flags 0x20/0x40 and codec 0x0b).
"""
import os
import struct
import subprocess
import tempfile

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PAGE = 0x800
PACKET = 320
TOC = 0xFC


def _u16(b, o):
    return struct.unpack_from("<H", b, o)[0]


def _u32(b, o):
    return struct.unpack_from("<I", b, o)[0]


def read_at(path, off, n):
    with open(path, "rb") as f:
        f.seek(off)
        return f.read(n)


class Container:
    """One song container: its bytes, and the (position, length) of every packet of channel 0."""

    def __init__(self, rpf, off):
        self.off = off
        h = read_at(rpf, off, 0x10000)
        if h[:4] != b"ADAT":
            raise ValueError(f"{off:#x} is not an AWC container")
        flags, n = _u16(h, 6), _u32(h, 8)
        o = 16 + (4 if flags & 0x40 else 0) + (2 * n if flags & 1 else 0) + (4 + 4 * n if flags & 0x20 else 0)
        raw = [_u32(h, o + 4 * i) for i in range(n)]
        o += 4 * n
        ci, streams = 0, []
        for r in raw:
            chunks = []
            for _ in range(r >> 29):
                c = struct.unpack_from("<Q", h, o + 8 * ci)[0]
                ci += 1
                chunks.append(((c >> 56) & 0xFF, c & 0xFFFFFFF, (c >> 28) & 0xFFFFFFF))
            streams.append(chunks)
        fmt = [c for c in streams[0] if c[0] == 0x48]
        data = [c for c in streams[0] if c[0] == 0x55]
        if not fmt or not data:
            raise ValueError(f"{off:#x} is not a streamed container")
        fo, (_, doff, dsize) = fmt[-1][1], data[-1]
        blocks, block_size, self.channels = _u32(h, fo), _u32(h, fo + 4), _u32(h, fo + 8)
        self.size = max(max(c[1] + c[2] for ch in streams for c in ch), doff + dsize)
        self.data = bytearray(read_at(rpf, off, self.size))
        # A club mix holds three stereo streams: the music, the crowd and the room. The music is the one
        # with the lowest signed headroom (the loudest).
        head = [struct.unpack_from("<h", h, fo + 12 + 16 * i + 8)[0] for i in range(self.channels)]
        self.music = head.index(min(head))
        self.layers = [[] for _ in range(self.channels)]
        for blk in range(blocks):
            base = doff + blk * block_size
            counts = [_u32(self.data, base + c * 0x18 + 4) for c in range(self.channels)]
            pos = (self.channels * 0x18 + 4 * sum(counts) + 0x7FF) & ~0x7FF
            for c, ne in enumerate(counts):
                for pg in range(ne):
                    p, end = base + pos + pg * PAGE, base + pos + (pg + 1) * PAGE
                    while p + 2 <= end:
                        ln = _u16(self.data, p)
                        if ln == 0:
                            break
                        self.layers[c].append((p + 2, ln))
                        p += 2 + ln
                pos += ne * PAGE
        self.slots = self.layers[0] if self.channels != 3 else self.layers[self.music]

    def music_slots(self):
        """The full-size packets after the leading silence: the ones a new song fills."""
        lead = 0
        while lead < len(self.slots) and self.slots[lead][1] != PACKET:
            lead += 1
        return [s for s in self.slots[lead:] if s[1] == PACKET]

    def compatible(self):
        ms = self.music_slots()
        return self.channels == 1 and bool(ms) and all(self.data[p] == TOC for p, _ in ms[:50])

    def club(self):
        """A club mix: three layers, each a whole stereo stream in the songs' own format."""
        return self.channels == 3 and all(
            len(x) == len(self.slots) and sum(n != PACKET for _, n in x) < 50 and all(self.data[p] == TOC for p, _ in x[:50])
            for x in self.layers)

    def seconds(self):
        return len(self.music_slots()) * 0.02


def streams_seconds(rpf, off):
    """A club mix's length, from its first packets' samples per block (without reading all of it)."""
    h = read_at(rpf, off, 0x10000)
    flags, n = _u16(h, 6), _u32(h, 8)
    o = 16 + (4 if flags & 0x40 else 0) + (2 * n if flags & 1 else 0) + (4 + 4 * n if flags & 0x20 else 0)
    count = _u32(h, o) >> 29
    for i in range(count):
        c = struct.unpack_from("<Q", h, o + 4 * n + 8 * i)[0]
        if c >> 56 == 0x48:
            return _u32(h, (c & 0xFFFFFFF) + 16) / 96000  # stereo samples, counted per ear
    raise ValueError(f"{off:#x} has no format chunk")


def opus_packets(ffmpeg, src, seconds, start=0.0, length=None, fade=False):
    """`src` from `start` (for `length` seconds), loudness-matched to the stations (about -14 LUFS),
    padded or cut to `seconds`, as 320-byte CELT 20 ms stereo packets. `fade`: 4 s fade at the cut."""
    n = int(round(seconds * 48000)) + 960
    flt = "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000"
    if fade:
        flt += f",afade=t=out:st={max(0.0, seconds - 4):.3f}:d=4"
    flt += f",apad=whole_len={n},atrim=end_sample={n}"
    tmp = tempfile.mkdtemp(prefix="radioswap_")
    ogg = os.path.join(tmp, "song.ogg")
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-ss", f"{start:.3f}"]
    if length:
        cmd += ["-t", f"{length:.3f}"]
    cmd += ["-i", src, "-vn", "-ac", "2", "-af", flt, "-c:a", "libopus", "-b:a", "128k", "-vbr", "off",
            "-application", "lowdelay", "-frame_duration", "20", ogg]
    subprocess.run(cmd, check=True, creationflags=NO_WINDOW)
    data = open(ogg, "rb").read()
    os.remove(ogg)
    os.rmdir(tmp)
    return _packets(data)


def _packets(data):
    """The Opus packets of an Ogg file, without its two headers."""
    packets, cur, p = [], b"", 0
    while p < len(data):
        if data[p:p + 4] != b"OggS":
            raise ValueError("bad Ogg page from ffmpeg")
        nseg = data[p + 26]
        q = p + 27 + nseg
        for s in data[p + 27:p + 27 + nseg]:
            cur += data[q:q + s]
            q += s
            if s < 255:
                packets.append(cur)
                cur = b""
        p = q
    return [x for x in packets if not x.startswith((b"OpusHead", b"OpusTags"))]


def fill(container, packets):
    """The container's bytes with its music packets replaced by `packets` (same count and size)."""
    ms = container.music_slots()
    if len(packets) < len(ms):
        raise ValueError(f"{len(packets)} packets for {len(ms)} slots")
    packets = packets[: len(ms)]
    bad = [len(x) for x in packets if len(x) != PACKET]
    if bad:
        raise ValueError(f"{len(bad)} packets are not {PACKET} bytes (is ffmpeg built with libopus?)")
    if {x[0] for x in packets} != {TOC}:
        raise ValueError("ffmpeg made a different Opus mode than the game's (expected CELT 20 ms stereo)")
    out = bytearray(container.data)
    for (pos, ln), x in zip(ms, packets):
        out[pos:pos + ln] = x
    return bytes(out)


def to_ogg(container_bytes_or_container, out):
    """A container's packets as a playable Ogg Opus file (to check a result by ear)."""
    c = container_bytes_or_container
    packets = [bytes(c.data[p:p + n]) for p, n in c.slots]

    def crc(d):
        r = 0
        for byte in d:
            r ^= byte << 24
            for _ in range(8):
                r = ((r << 1) ^ 0x04C11DB7) & 0xFFFFFFFF if r & 0x80000000 else (r << 1) & 0xFFFFFFFF
        return r

    seq = [0]

    def page(pk, gp, flag):
        segs, body = b"", b""
        for x in pk:
            segs += bytes([255] * (len(x) // 255) + [len(x) % 255])
            body += x
        d = bytearray(b"OggS" + bytes([0, flag]) + struct.pack("<qIII", gp, 0x52535750, seq[0], 0)
                      + bytes([len(segs)]) + segs + body)
        struct.pack_into("<I", d, 22, crc(d))
        seq[0] += 1
        return bytes(d)

    head = b"OpusHead" + bytes([1, 2]) + struct.pack("<HIhB", 0, 48000, 0, 0)
    tags = b"OpusTags" + struct.pack("<I", 9) + b"radioswap" + struct.pack("<I", 0)
    pages, gp = [page([head], 0, 2), page([tags], 0, 0)], 0
    for i in range(0, len(packets), 50):
        grp = packets[i:i + 50]
        gp += 960 * len(grp)
        pages.append(page(grp, gp, 4 if i + 50 >= len(packets) else 0))
    open(out, "wb").write(b"".join(pages))


def mix_packets(ffmpeg, songs, seconds, fade=4.0, progress=lambda s: None):
    """`songs` one into the next, `fade` seconds across, until `seconds` are full (starting over when they
    run out), as packets for a club mix. Each song is loudness-matched on its own; the end fades out."""
    import numpy as np
    rate, total = 48000, int(round(seconds * 48000)) + 960
    over = int(fade * rate)
    up = np.sqrt(np.linspace(0, 1, over, dtype=np.float32))[:, None]
    fd, ogg = tempfile.mkstemp(suffix=".ogg", prefix="radioswap_")
    os.close(fd)
    enc = subprocess.Popen([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "f32le", "-ar", "48000", "-ac", "2",
                            "-i", "-", "-c:a", "libopus", "-b:a", "128k", "-vbr", "off", "-application", "lowdelay",
                            "-frame_duration", "20", ogg], stdin=subprocess.PIPE, creationflags=NO_WINDOW)
    try:
        done, tail, i = 0, None, 0

        def put(x):
            nonlocal done
            x = x[: total - done]
            left = total - done - over  # samples before the last fade
            if len(x) > left:
                x = x.copy()
                a = max(0, left)
                x[a:] *= np.linspace(1, 0, over, dtype=np.float32)[a - left:a - left + len(x) - a, None]
            enc.stdin.write(np.clip(x, -1, 1).astype("<f4").tobytes())
            done += len(x)
            progress(done / rate)

        while done < total:
            s = songs[i % len(songs)]
            i += 1
            raw = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-ss", f"{s.get('start', 0):.3f}",
                                  "-t", f"{s['length']:.3f}", "-i", s["file"], "-vn", "-ac", "2", "-af",
                                  "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000", "-f", "f32le", "-"],
                                 capture_output=True, check=True, creationflags=NO_WINDOW).stdout
            x = np.frombuffer(raw[: len(raw) // 8 * 8], "<f4").reshape(-1, 2)
            if len(x) < 2 * over + rate:
                raise ValueError(f"{s['file']} is too short for a mix")
            if tail is not None:
                put(tail * up[::-1] + x[:over] * up)
                x = x[over:]
            put(x[:-over])
            tail = x[-over:]
        enc.stdin.close()
        if enc.wait():
            raise ValueError("ffmpeg could not encode the mix")
        with open(ogg, "rb") as f:
            return _packets(f.read())
    finally:
        if enc.poll() is None:
            enc.kill()
            enc.wait()
        os.remove(ogg)
