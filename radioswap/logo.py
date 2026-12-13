"""Station logos in data/ttdb/ui/ttdb_ui.ttpf (RDS5 texture store).

Layout (from leonida-radio's ttdb.rs, after bcpack-rs):
  0x04 u32 entry count N, 0x10 u32 ETPF offset / 256, 0x18 N x (u32 a, u32 b) chunk entries:
  packed offset (a & 0x3FFFFFF) * 256, codec (a >> 24) & 0x3C (0x20 zlib, 0x00 stored, others BCPack),
  unpacked offset ((a >> 30) | (b & 0xFFFFF) << 2) * 4096.
  ETPF: 'ETPF', count at +8, 16-byte descriptors from +0x10 (w0: width-1 bits 0-13, height-1 bits 14-27;
  w1 low 12 bits = format; w2 bits 0-20 = unpacked offset / 4096), then an 8-byte hash per texture.

BC1 and BC7 logos stored whole in one zlib or stored chunk can be replaced here: the new image is encoded
to the same format (BC7 as mode 6) with the same block layout and served by a runner's stream replacement (LARP_REPLACE_STREAMS),
so the .ttpf file itself never changes.
"""
import struct
import zlib

import numpy as np
from PIL import Image

BC1_FORMATS = (0x238, 0x239)
BC7_FORMATS = (0x310,)
ENCODERS = BC1_FORMATS + BC7_FORMATS
# block index -> (x, y): bit pattern, LSB first (leonida-radio ttdb.rs, whole-texture patterns)
PATTERNS = {
    (32, 32, 8): "yxxyyxyxyx",
    (64, 64, 8): "xyyxxyxyxxyy",
    (128, 128, 8): "xyxxyyxyxyxyxy",
    (64, 64, 16): "yyxxyxyxxxyy",
}


def _bits(pattern, idx):
    x = y = xi = yi = 0
    for k, c in enumerate(pattern):
        bit = (idx >> k) & 1
        if c == "x":
            x |= bit << xi
            xi += 1
        else:
            y |= bit << yi
            yi += 1
    return x, y


def _block(fmt):
    return 16 if fmt in BC7_FORMATS else 8


class Store:
    def __init__(self, path):
        self.path = path
        b = open(path, "rb").read()
        self.size = len(b)
        if b[:4] != b"RDS5":
            raise ValueError("not an RDS5 texture store")
        n = struct.unpack_from("<I", b, 4)[0]
        self.chunks = []
        for i in range(n):
            a, c = struct.unpack_from("<II", b, 0x18 + 8 * i)
            self.chunks.append(dict(off=(a & 0x3FFFFFF) * 256, codec=(a >> 24) & 0x3C,
                                    vstart=((a >> 30) | (c & 0xFFFFF) << 2) * 4096))
        for i in range(len(self.chunks) - 1):
            self.chunks[i]["end_off"] = self.chunks[i + 1]["off"]
            self.chunks[i]["vlen"] = self.chunks[i + 1]["vstart"] - self.chunks[i]["vstart"]
        self.chunks = self.chunks[:-1]  # the last entry only ends the table
        etpf = struct.unpack_from("<I", b, 0x10)[0] * 256
        if b[etpf:etpf + 4] != b"ETPF":
            raise ValueError("no ETPF index")
        count = struct.unpack_from("<I", b, etpf + 8)[0]
        desc = etpf + 0x10
        hashes = desc + 16 * count
        self.textures = []
        for i in range(count):
            w0, w1, w2, _ = struct.unpack_from("<4I", b, desc + 16 * i)
            self.textures.append(dict(index=i, width=(w0 & 0x3FFF) + 1, height=((w0 >> 14) & 0x3FFF) + 1,
                                      fmt=w1 & 0xFFF, vstart=(w2 & 0x1FFFFF) * 4096,
                                      hash=struct.unpack_from("<Q", b, hashes + 8 * i)[0]))
        self._bytes = b

    def chunk_of(self, tex):
        """The chunk that starts with this texture and holds all of its level 0, or None."""
        need = (tex["width"] // 4) * (tex["height"] // 4) * _block(tex["fmt"])
        for c in self.chunks:
            if c["vstart"] == tex["vstart"]:
                if c["codec"] in (0x00, 0x20) and c["vlen"] >= need:
                    return c
                return None
        return None

    def plain(self, c):
        raw = self._bytes[c["off"]:c["end_off"]]
        if c["codec"] == 0x20:
            return zlib.decompressobj().decompress(raw)[: c["vlen"]]
        return raw[: c["vlen"]]

    def why_not(self, tex):
        if tex["fmt"] not in ENCODERS:
            return f"format {tex['fmt']:#x} is not BC1 or BC7"
        if (tex["width"] // 4, tex["height"] // 4, _block(tex["fmt"])) not in PATTERNS:
            return f"size {tex['width']}x{tex['height']} has no known block layout"
        if self.chunk_of(tex) is None:
            return "not stored whole in a zlib/stored chunk (BCPack or split)"
        return None


def _rgb565(c):
    return (((c >> 11) & 31) * 255 // 31, ((c >> 5) & 63) * 255 // 63, (c & 31) * 255 // 31)


def _to565(c):
    r, g, b = [int(max(0, min(255, round(v)))) for v in c]
    return ((r * 31 + 127) // 255) << 11 | ((g * 63 + 127) // 255) << 5 | ((b * 31 + 127) // 255)


def _decode_block(b):
    c0, c1, idx = struct.unpack("<HHI", b)
    p0, p1 = _rgb565(c0), _rgb565(c1)
    if c0 > c1:
        pal = [p0, p1, tuple((2 * a + c) // 3 for a, c in zip(p0, p1)), tuple((a + 2 * c) // 3 for a, c in zip(p0, p1))]
    else:
        pal = [p0, p1, tuple((a + c) // 2 for a, c in zip(p0, p1)), (0, 0, 0)]
    return [pal[(idx >> (2 * i)) & 3] for i in range(16)]


def _encode_block(px):
    a = np.array(px, dtype=float)
    mean = a.mean(0)
    if np.allclose(a, a[0]):
        c = _to565(mean)
        return struct.pack("<HHI", c, c, 0)
    w, v = np.linalg.eigh(np.cov((a - mean).T))
    axis = v[:, -1]
    proj = (a - mean) @ axis
    c0, c1 = _to565(mean + axis * proj.max()), _to565(mean + axis * proj.min())
    if c0 < c1:
        c0, c1 = c1, c0
    if c0 == c1:
        return struct.pack("<HHI", c0, c1, 0)
    p0, p1 = np.array(_rgb565(c0), float), np.array(_rgb565(c1), float)
    pal = np.array([p0, p1, (2 * p0 + p1) / 3, (p0 + 2 * p1) / 3])
    k = ((a[:, None, :] - pal[None, :, :]) ** 2).sum(2).argmin(1)
    idx = 0
    for i, kk in enumerate(k):
        idx |= int(kk) << (2 * i)
    return struct.pack("<HHI", c0, c1, idx)


_W4 = np.array([0, 4, 9, 13, 17, 21, 26, 30, 34, 38, 43, 47, 51, 55, 60, 64])


def _encode_bc7(px):
    """One BC7 block, mode 6 (one subset, 7-bit ends plus a shared low bit, 4-bit indexes), opaque."""
    a = np.array(px, dtype=float)
    m = a.mean(0)
    v = np.linalg.eigh(np.cov((a - m).T) + 1e-9 * np.eye(3))[1][:, -1]
    q = (a - m) @ v
    ends = [np.clip(np.round((np.clip(m + v * e, 0, 255) - 1) / 2), 0, 127).astype(int) for e in (q.min(), q.max())]
    full = [e * 2 + 1 for e in ends]
    pal = ((64 - _W4)[:, None] * full[0] + _W4[:, None] * full[1] + 32) >> 6
    k = ((a[:, None] - pal[None]) ** 2).sum(2).argmin(1)
    if k[0] > 7:  # the first index has 3 bits: its top bit is taken as 0
        ends, k = ends[::-1], 15 - k
    n, pos = 1 << 6, 7
    for ch in range(3):
        for e in ends:
            n |= int(e[ch]) << pos
            pos += 7
    n |= (127 | 127 << 7 | 3 << 14) << pos  # alpha 255 and the two low bits
    pos += 16
    for i, x in enumerate(k):
        n |= int(x) << pos
        pos += 4 if i else 3
    return n.to_bytes(16, "little")


def _decode_bc7(b):
    """Mode 6 only: what `_encode_bc7` writes."""
    n = int.from_bytes(b, "little")
    if n & 127 != 64:
        raise ValueError("not a mode 6 block")
    ends = [[((n >> (7 + 14 * c + 7 * s)) & 127) * 2 + 1 for c in range(3)] for s in (0, 1)]
    pos, out = 65, []
    for i in range(16):
        bits = 4 if i else 3
        w = int(_W4[(n >> pos) & ((1 << bits) - 1)])
        pos += bits
        out.append(tuple(((64 - w) * ends[0][c] + w * ends[1][c] + 32) >> 6 for c in range(3)))
    return out


def decode(data, w, h, fmt=0x238):
    bw, bh, size = w // 4, h // 4, _block(fmt)
    pat, block = PATTERNS[(bw, bh, size)], _decode_bc7 if size == 16 else _decode_block
    img = Image.new("RGB", (w, h))
    px = img.load()
    for n in range(bw * bh):
        x, y = _bits(pat, n)
        for j, c in enumerate(block(data[size * n: size * n + size])):
            px[x * 4 + j % 4, y * 4 + j // 4] = c
    return img


def encode(image, w, h, fmt=0x238):
    """An image (cropped to a centred square first) as BC1 or BC7 blocks in the store's layout."""
    img = image.convert("RGB")
    side = min(img.size)
    left, top = (img.width - side) // 2, (img.height - side) // 2
    img = img.crop((left, top, left + side, top + side)).resize((w, h), Image.LANCZOS)
    px = img.load()
    bw, bh, size = w // 4, h // 4, _block(fmt)
    pat, block = PATTERNS[(bw, bh, size)], _encode_bc7 if size == 16 else _encode_block
    out = bytearray(bw * bh * size)
    for n in range(bw * bh):
        x, y = _bits(pat, n)
        out[size * n: size * n + size] = block([px[x * 4 + j % 4, y * 4 + j // 4] for j in range(16)])
    return bytes(out)


def replacement(store, tex, image):
    """(file offset of the chunk, its new plain bytes) with the logo replaced."""
    why = store.why_not(tex)
    if why:
        raise ValueError(f"this logo cannot be replaced: {why}")
    c = store.chunk_of(tex)
    data = bytearray(store.plain(c))
    new = encode(image, tex["width"], tex["height"], tex["fmt"])
    data[: len(new)] = new
    return c["off"], bytes(data)
