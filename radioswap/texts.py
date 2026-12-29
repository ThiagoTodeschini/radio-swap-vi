"""Song titles and station names, rewritten inside the game's own text tables at the same size.

A text table (layout from vicerpf's texttable.rs) is a resource with a header ('0DRP' at +0x10) and
regions at +0x38 (count u16 at +0x4C), 16 bytes each {u32 kind, u32 size, u64 pointer 0x50000000+off}:
0x10 = a page of NUL-terminated UTF-8 strings; 0xA8478889 = values, 16 bytes each, whose second u64 is
string offset << 20 | (4 + page); 0x0101 = the hash map, slots {u32 key, u32 0, u64 index << 24 | 1}.
0x10075946 (some languages, e.g. pt-BR) = the inflected forms of names ("o Banshee", "do Banshee", and
the characters' names), 32 bytes each, whose first u64 is a string word like the values' second one.
Keys are joaat hashes of labels: radio songs use '<track id>S' (title) and '<track id>A' (artist).

Rebuilding data.rpf (as vicerpf can) makes the game hang at a black screen under larp, so nothing is
written to data.rpf: the bytes the replaced songs' old texts took are reused for the new ones (equal
texts stored once), the values are repointed, and the changed chunks are served by the runner's stream
replacement (LARP_REPLACE_STREAMS) at their offsets in data.rpf.
"""
import struct
import zlib


class Full(ValueError):
    """The texts need more room than their page has."""


def joaat(s):
    h = 0
    for c in s.lower().encode():
        h = (h + c) & 0xFFFFFFFF
        h = (h + (h << 10)) & 0xFFFFFFFF
        h ^= h >> 6
    h = (h + (h << 3)) & 0xFFFFFFFF
    h ^= h >> 11
    return (h + (h << 15)) & 0xFFFFFFFF


def _u32(d, o):
    return struct.unpack_from("<I", d, o)[0]


def _u64(d, o):
    return struct.unpack_from("<Q", d, o)[0]


def _inflate(f, off, size):
    f.seek(off)
    out = zlib.decompressobj().decompress(f.read(size + (1 << 16)), size)
    if len(out) != size:
        raise ValueError(f"chunk at {off} inflates to {len(out)} bytes, not {size}")
    return out


def _layout(d):
    if d[0x10:0x14] != b"0DRP":
        raise ValueError("not a text table")
    regions = _u64(d, 0x38) - 0x50000000
    pages, values, hmap = [], None, None
    for i in range(struct.unpack_from("<H", d, 0x4C)[0]):
        o = regions + 16 * i
        kind, size, at = _u32(d, o), _u32(d, o + 4), _u64(d, o + 8) - 0x50000000
        if kind == 0x10:
            pages.append((at, size))
        elif kind == 0xA8478889:
            values = (at, size)
        elif kind == 0x0101:
            hmap = (at, size)
    keys = {}
    o = hmap[0]
    while o + 16 <= hmap[0] + hmap[1]:
        key, zero, v = _u32(d, o), _u32(d, o + 4), _u64(d, o + 8)
        if zero == 0 and v & 0xFFFFFF == 1 and (v >> 24) < values[1] // 16:
            keys.setdefault(key, values[0] + 16 * (v >> 24) + 8)
        o += 16
    return pages, keys


def _forms(d):
    """Offsets of the string words of the inflected forms (no label leads to these)."""
    regions = _u64(d, 0x38) - 0x50000000
    for i in range(struct.unpack_from("<H", d, 0x4C)[0]):
        o = regions + 16 * i
        if _u32(d, o) == 0x10075946:
            size, at = _u32(d, o + 4), _u64(d, o + 8) - 0x50000000
            return list(range(at, at + size - 31, 32))
    return []


def _where(pages, word):
    page = (word & 0xFFFFF) - 4
    return page, pages[page][0] + (word >> 20), pages[page][0]


def read(f, chunks, keys):
    """{key: text} for these keys of the table stored in `chunks` [(offset, plain size)]."""
    d = b"".join(_inflate(f, o, s) for o, s in chunks)
    pages, slot = _layout(d)
    out = {}
    for k in keys:
        if k in slot:
            _, at, _ = _where(pages, _u64(d, slot[k]))
            out[k] = d[at:d.index(b"\0", at)].decode("utf-8", "replace")
    return out


def words(f, chunks):
    """Every string word of the table: what points at a text."""
    d = b"".join(_inflate(f, o, s) for o, s in chunks)
    return {_u64(d, w) for w in [*_layout(d)[1].values(), *_forms(d)]}


def rewrite(f, chunks, texts, skip=None, gone=frozenset()):
    """texts {key: str} put into the table at the same size. Each string page is laid out again from
    its start (every text it holds, equal texts once, no gaps) and every value pointing into it is
    repointed, so any set of texts fits as long as the page's total does. Returns {offset: new plain
    bytes} for the chunks that changed. Raises if a changed label shares its value with one that is not
    changed (a list in `skip` collects those labels instead, left as they are), or if a page would overflow.
    `gone`: words of the table before another mod changed it; a text only those point at is dropped."""
    plains = [_inflate(f, o, s) for o, s in chunks]
    d = bytearray(b"".join(plains))
    pages, slot = _layout(d)
    texts = {k: v.encode("utf-8") for k, v in texts.items()}
    missing = [hex(k) for k in texts if k not in slot]
    if skip is not None:
        skip += [k for k in texts if k not in slot]
        texts = {k: v for k, v in texts.items() if k in slot}
        missing = []
    if missing:
        raise ValueError(f"labels not in this table: {missing[:5]}")
    if any(b"\0" in t for t in texts.values()):
        raise ValueError("a text holds a NUL")
    # value word offset -> the keys that use it
    users = {}
    for k, w in slot.items():
        users.setdefault(w, set()).add(k)
    for k in list(texts):
        if k not in texts:
            continue
        others = users[slot[k]] - set(texts)
        if others and skip is not None:  # every label on this value keeps its old text
            for o in users[slot[k]] & set(texts):
                skip.append(o)
                del texts[o]
        elif others:
            raise ValueError(f"the value of {k:#010x} is shared with labels not being changed")
        else:  # labels on one value can only show one text
            for o in users[slot[k]]:
                texts[o] = texts[k]
    # every string value, by page: word offset -> its text (new or old)
    by_page = {}
    for w in users:
        word = _u64(d, w)
        if (word & 0xFFFFF) < 4:
            continue
        page, at, _ = _where(pages, word)
        k = next(iter(users[w]))
        t = texts[k] if k in texts else bytes(d[at:d.index(b"\0", at)])
        by_page.setdefault(page, {})[w] = t
    # the inflected forms point into the same pages: they keep their text and move with it
    for w in _forms(d):
        word = _u64(d, w)
        if (word & 0xFFFFF) < 4:
            continue
        page, at, _ = _where(pages, word)
        by_page.setdefault(page, {})[w] = bytes(d[at:d.index(b"\0", at)])
    for page, words in by_page.items():
        start, size = pages[page]
        # a string nothing known points at means a reference this code would break: refuse
        known = {_u64(d, w) >> 20 for w in words}
        pos = 0
        while pos < size:
            end = d.index(b"\0", start + pos) - start
            if end > pos and pos not in known and (pos << 20 | (4 + page)) not in gone:
                raise ValueError(f"page {page} holds a text with an unknown reference at {pos:#x}")
            pos = end + 1
        uniq, pos, place = sorted(set(words.values())), 0, {}
        need = sum(len(t) + 1 for t in uniq)
        if need > size:
            raise Full(f"the texts need {need} bytes, the page holds {size}: shorten some titles or "
                       f"artists in plan.json")
        body = bytearray(size)
        for t in uniq:
            body[pos:pos + len(t)] = t
            place[t] = pos
            pos += len(t) + 1
        d[start:start + size] = body
        for w, t in words.items():
            struct.pack_into("<Q", d, w, (place[t] << 20) | (4 + page))
    pages2, slot2 = _layout(d)
    for k, t in texts.items():
        _, at, _ = _where(pages2, _u64(d, slot2[k]))
        assert bytes(d[at:d.index(b"\0", at)]) == t
    out, pos = {}, 0
    for (off, size), plain in zip(chunks, plains):
        new = bytes(d[pos:pos + size])
        pos += size
        if new != plain:
            out[off] = new
    return out
