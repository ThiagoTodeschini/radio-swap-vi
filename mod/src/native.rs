//! Native engines (VODKA's Native renderer, bogdy DELUXE, Darner): the title is the program itself and never asks
//! for DirectStorage. The engine puts a jump of its own at the start of the title's file functions instead. This
//! waits for those jumps and takes their place, handing every call on; a read of a replaced chunk goes on as a
//! read of our `.rsz` file, which the engine opens like any file of the title's.

use super::*;

/// The title's functions, build 1.0.2.1, by where they are in it.
const OPEN: usize = 0x28C_8BE0;
const READ: usize = 0x28C_9680;
const READ_FILE: usize = 0x28C_9730;
const READ_MANY: usize = 0x28C_97C0;
/// The last of these the engines replace.
const PAGES: usize = 0x28C_9910;
/// The date in the title's headers.
const BUILD: u32 = 1_794_606_036;

/// How `data.rpf` (its size) and `ttdb_ui.ttpf` (the entries of its table) of that build are known: the title's
/// file objects have no name.
const DATA_RPF: u64 = 481_544_304;
const TTDB_UI: u32 = 0x2E88;

/// The title's object of an open file.
#[repr(C)]
struct GameFile {
    file: usize,
    bytes: u64,
    time: u64,
    next: u64,
    table: *const u64,
    entries: u32,
}

#[repr(C)]
struct Listed<T> {
    first: *const T,
    count: u32,
}

#[repr(C)]
struct Range {
    at: usize,
    bytes: u64,
}

type Open = extern "system" fn(usize, *const u8) -> *const GameFile;
type Read = extern "system" fn(usize, *mut c_void, *const GameFile, u64, usize, usize, u64, u8) -> u64;
type ReadFile = extern "system" fn(usize, *mut c_void, *const GameFile, u64, usize, usize, u64) -> u64;
type ReadMany = extern "system" fn(usize, *mut c_void, *const GameFile, u64, u32, *const Listed<Range>, *const Listed<u64>, u8) -> u64;

static OPEN0: AtomicUsize = AtomicUsize::new(0);
static READ0: AtomicUsize = AtomicUsize::new(0);
static READ_FILE0: AtomicUsize = AtomicUsize::new(0);
static READ_MANY0: AtomicUsize = AtomicUsize::new(0);
/// Our files the engine has opened, by the blob's address; 0: it could not.
static OPENED: Mutex<Vec<(usize, usize)>> = Mutex::new(Vec::new());

/// One piece of a file as the title describes it with a word: {bytes to the next one, bytes unpacked, zlib}.
fn piece(word: u64, kind: u8) -> Option<(u64, u32, bool)> {
    let long = |shift: u32| (word >> shift) & 0xFFF_FFF0;
    let half = |shift: u32| 0x1_0000 - ((word >> shift) & 0xFFFF);
    Some(match kind {
        2 => (long(28), (word as u32 & 0xFF_FFFF) << 4, word >> 62 == 3),
        3 => (half(16) + (word >> 16 & 0xF), half(0) as u32, word >> 60 & 3 == 3),
        4 => (long(24), word as u32 & 0xFFF_FFFF, word >> 56 & 3 == 3),
        _ => return None,
    })
}

/// The word of kind 4 for a zlib piece of `stored` bytes that unpacks to `plain`.
fn word(stored: usize, plain: u32) -> u64 {
    let step = stored.next_multiple_of(16);
    (step as u64) << 24 | ((step - stored) as u64) << 52 | 3 << 56 | u64::from(plain)
}

fn blob(archive: &str, at: u64, plain: u32) -> Option<&'static Blob> {
    let b = BLOBS.get()?.get(&at)?.iter().find(|b| b.archive == archive)?;
    b.fits(at, plain).then_some(b)
}

/// The engine's object of a blob's file, opened the first time.
fn opened(b: &'static Blob) -> Option<*const GameFile> {
    let id = b as *const Blob as usize;
    let mut all = OPENED.lock().unwrap_or_else(|e| e.into_inner());
    let file = match all.iter().find(|o| o.0 == id) {
        Some(o) => o.1,
        None => {
            // `\\.\`: the title's own drives (g:, t:) are not the player's.
            let path = format!("\\\\.\\{}\0", b.path.display());
            // SAFETY: the engine's function, stored before anything was replaced.
            let open: Open = unsafe { std::mem::transmute(OPEN0.load(Acquire)) };
            let file = open(0, path.as_ptr()) as usize;
            if file == 0 {
                log(&format!("the engine cannot open {}: original kept", b.path.display()));
            }
            all.push((id, file));
            file
        }
    };
    (file != 0).then_some(file as *const GameFile)
}

/// Reads `b` in the place of a chunk. The stream starts behind the file's first four bytes.
fn give(device: usize, stream: *mut c_void, b: &'static Blob, to: usize, further: usize) -> Option<u64> {
    let file = opened(b)?;
    // SAFETY: as above.
    let next: Read = unsafe { std::mem::transmute(READ0.load(Acquire)) };
    Some(next(device, stream, file, 4, to, further, word(b.data.len(), b.plain), 4))
}

/// A stream's reads can be from memory; then `from` is no file.
unsafe fn from_file<'a>(stream: *mut c_void, from: *const GameFile) -> Option<&'a GameFile> {
    (stream.cast::<i32>().add(3).read() == 0).then(|| from.as_ref()).flatten()
}

fn text_piece(stream: *mut c_void, from: *const GameFile, at: u64, w: u64, kind: u8) -> Option<&'static Blob> {
    // Cheap first: nearly no read is at one of our places.
    if !BLOBS.get()?.contains_key(&at) {
        return None;
    }
    // SAFETY: the title's stream and file.
    let file = unsafe { from_file(stream, from) }?;
    let (_, plain, packed) = piece(w, kind)?;
    (file.bytes == DATA_RPF && packed).then(|| blob("data.rpf", at, plain)).flatten()
}

extern "system" fn read(device: usize, stream: *mut c_void, from: *const GameFile, at: u64, to: usize, further: usize, w: u64, kind: u8) -> u64 {
    if let Some(done) = text_piece(stream, from, at, w, kind).and_then(|b| give(device, stream, b, to, further)) {
        return done;
    }
    // SAFETY: as above.
    let next: Read = unsafe { std::mem::transmute(READ0.load(Acquire)) };
    next(device, stream, from, at, to, further, w, kind)
}

extern "system" fn read_many(
    device: usize, stream: *mut c_void, from: *const GameFile, start: u64, first: u32, ranges: *const Listed<Range>, words: *const Listed<u64>, kind: u8,
) -> u64 {
    // SAFETY: as above; the title's lists.
    let (next, all, room) = unsafe {
        let next: ReadMany = std::mem::transmute(READ_MANY0.load(Acquire));
        let (w, r) = (&*words, &*ranges);
        if w.count == 0 || r.count == 0 {
            return next(device, stream, from, start, first, ranges, words, kind);
        }
        (next, std::slice::from_raw_parts(w.first, w.count as usize), std::slice::from_raw_parts(r.first, r.count as usize))
    };
    let places = || all.iter().scan(start, |at, &w| {
        let here = *at;
        *at += piece(w, kind)?.0;
        Some((here, w))
    });
    if !places().skip(first as usize).any(|(at, w)| text_piece(stream, from, at, w, kind).is_some()) {
        return next(device, stream, from, start, first, ranges, words, kind);
    }
    // One of ours is among them: the same pieces one by one, into the ranges they fill in turn.
    let (mut range, mut within) = (0, 0u64);
    for (i, (at, w)) in places().enumerate() {
        let Some(into) = room.get(range) else { break };
        if i >= first as usize {
            read(device, stream, from, at, into.at, within as usize, w, kind);
        }
        within += piece(w, kind).map_or(0, |p| u64::from(p.1));
        if within >= into.bytes {
            (range, within) = (range + 1, 0);
        }
    }
    1
}

/// {first byte unpacked, bytes unpacked} of the block that lies at `offset` of a packed file, if it is zlib.
fn block(table: &[u64], offset: u64) -> Option<(u64, u64)> {
    let first = |w: u64| (w >> 30 & 0x3F_FFFF) * 4096;
    let i = table.iter().position(|w| (w & 0x3FF_FFFF) * 256 == offset && w >> 26 & 8 != 0)?;
    Some((first(table[i]), first(*table.get(i + 1)?).checked_sub(first(table[i]))?))
}

extern "system" fn read_file(device: usize, stream: *mut c_void, from: *const GameFile, at: u64, to: usize, further: usize, bytes: u64) -> u64 {
    // SAFETY: as above.
    let next: ReadFile = unsafe { std::mem::transmute(READ_FILE0.load(Acquire)) };
    // SAFETY: the title's stream, file and table.
    let table = unsafe { from_file(stream, from) }
        .filter(|f| f.entries == TTDB_UI && !f.table.is_null())
        .map(|f| unsafe { std::slice::from_raw_parts(f.table, f.entries as usize) });
    let Some(table) = table else { return next(device, stream, from, at, to, further, bytes) };
    let end = at + bytes;
    let mut ours: Vec<(u64, u64, &'static Blob)> = (BLOBS.get().into_iter().flatten())
        .filter_map(|(&offset, _)| {
            let (first, n) = block(table, offset)?;
            (n != 0 && first >= at && first + n <= end).then_some(())?;
            Some((first, n, blob("ttdb_ui.ttpf", offset, n as u32)?))
        })
        .collect();
    ours.sort_unstable_by_key(|o| o.0);
    let mut now = at;
    for (first, n, b) in ours {
        if opened(b).is_none() {
            continue;
        }
        if first > now {
            next(device, stream, from, now, to, further + (now - at) as usize, first - now);
        }
        give(device, stream, b, to, further + (first - at) as usize);
        now = first + n;
    }
    if now < end {
        next(device, stream, from, now, to, further + (now - at) as usize, end - now);
    }
    1
}

/// Where the jump at `at` goes, if one is there.
unsafe fn jump(at: usize) -> Option<usize> {
    let b = (at as *const [u8; 16]).read_volatile();
    match b {
        [0xE9, a, b, c, d, ..] => Some((at + 5).wrapping_add_signed(i32::from_le_bytes([a, b, c, d]) as isize)),
        [0xFF, 0x25, 0, 0, 0, 0, to @ ..] => Some(usize::from_le_bytes(to[..8].try_into().ok()?)),
        _ => None,
    }
}

/// The base of the running program if it is the title, as in a native engine.
pub(super) unsafe fn program() -> Option<usize> {
    let base = GetModuleHandleW(std::ptr::null()) as usize;
    let pe = base + ((base + 0x3c) as *const u32).read() as usize;
    (((pe + 8) as *const u32).read_unaligned() == BUILD && image_size(base) > IMPORT_RVA).then_some(base)
}

/// A page within reach of a 32-bit jump from the title.
unsafe fn near(base: usize) -> Option<usize> {
    let after = (base + image_size(base)).next_multiple_of(0x1_0000);
    (0..0x6000).flat_map(|i| [after + i * 0x1_0000, base.wrapping_sub((i + 1) * 0x1_0000)])
        .map(|at| VirtualAlloc(at as *mut c_void, 0x1000, 0x3000, 0x40) as usize)
        .find(|&at| at != 0)
}

pub(super) fn run(base: usize) {
    log("native engine: waiting for its file functions");
    let there = || [OPEN, READ, READ_FILE, READ_MANY, PAGES].iter().all(|f| unsafe { jump(base + f) }.is_some());
    // SAFETY: code of the title's, which stays mapped.
    if !(0..120_000).any(|_| {
        there() || {
            std::thread::sleep(std::time::Duration::from_millis(1));
            false
        }
    }) {
        return log("the engine's file functions did not show up: nothing is replaced");
    }
    // SAFETY: each function begins with the engine's jump (at least eight bytes, at a multiple of 16), so one
    // aligned write of eight bytes changes it whole, whoever runs it.
    unsafe {
        let Some(page) = near(base) else { return log("no room near the game: nothing is replaced") };
        OPEN0.store(jump(base + OPEN).unwrap_or_default(), Release);
        let hooks = [
            (READ, &READ0, read as *const () as usize),
            (READ_FILE, &READ_FILE0, read_file as *const () as usize),
            (READ_MANY, &READ_MANY0, read_many as *const () as usize),
        ];
        for (i, (_, _, ours)) in hooks.iter().enumerate() {
            let at = (page + i * 16) as *mut u8;
            at.cast::<[u8; 6]>().write([0xFF, 0x25, 0, 0, 0, 0]);
            at.add(6).cast::<usize>().write_unaligned(*ours);
        }
        // All `next`s first: one hook calls another's.
        for (rva, next, _) in &hooks {
            next.store(jump(base + rva).unwrap_or_default(), Release);
        }
        for (i, (rva, _, _)) in hooks.iter().enumerate() {
            let (at, mut old) = (base + rva, 0);
            if VirtualProtect(at as *mut c_void, 8, 0x40, &mut old) == 0 {
                return log("VirtualProtect failed: not everything is replaced");
            }
            let to = ((page + i * 16) as i64 - (at + 5) as i64) as i32;
            let mut code = [0xCC; 8];
            code[0] = 0xE9;
            code[1..5].copy_from_slice(&to.to_le_bytes());
            (*(at as *const AtomicU64)).store(u64::from_le_bytes(code), Release);
            VirtualProtect(at as *mut c_void, 8, old, &mut old);
            FlushInstructionCache(GetCurrentProcess(), at as *const c_void, 8);
        }
    }
    log("file functions hooked");
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn our_word_reads_back() {
        for stored in [1usize, 15, 16, 24_194, 49_822, 1_594_321] {
            let (step, plain, packed) = piece(word(stored, 4_456_448), 4).unwrap();
            assert_eq!((step as usize, plain, packed), (stored.next_multiple_of(16), 4_456_448, true));
            assert_eq!(step as usize - (word(stored, 1) >> 52 & 0xF) as usize, stored);
        }
    }

    #[test]
    fn a_block_is_found_by_where_it_lies() {
        // place 0x100 zlib from 0, place 0x300 zlib from 64 KiB, the end at 128 KiB.
        let w = |place: u64, how: u64, first: u64| place / 256 | how << 26 | (first / 4096) << 30;
        let table = [w(0x100, 8, 0), w(0x300, 8, 0x1_0000), w(0x500, 1, 0x2_0000), w(0x700, 0, 0x3_0000)];
        assert_eq!(block(&table, 0x300), Some((0x1_0000, 0x1_0000)));
        assert_eq!(block(&table, 0x500), None);
        assert_eq!(block(&table, 0x200), None);
    }

    static CALLS: Mutex<Vec<(u64, usize, u64)>> = Mutex::new(Vec::new());
    extern "system" fn plain_read(_: usize, _: *mut c_void, _: *const GameFile, at: u64, to: usize, further: usize, w: u64, k: u8) -> u64 {
        CALLS.lock().unwrap().push((at, to + further, piece(w, k).unwrap().1.into()));
        1
    }
    extern "system" fn plain_file(_: usize, _: *mut c_void, _: *const GameFile, at: u64, to: usize, further: usize, n: u64) -> u64 {
        CALLS.lock().unwrap().push((at, to + further, n));
        1
    }
    extern "system" fn plain_many(_: usize, _: *mut c_void, _: *const GameFile, _: u64, _: u32, _: *const Listed<Range>, _: *const Listed<u64>, _: u8) -> u64 {
        CALLS.lock().unwrap().push((0, 0, 0));
        1
    }
    extern "system" fn plain_open(_: usize, _: *const u8) -> *const GameFile {
        8 as *const GameFile
    }

    #[test]
    fn only_our_chunks_are_read_from_our_files() {
        let one = |archive: &str, plain| Blob { archive: archive.into(), path: "x".into(), plain, data: vec![0; 100], served: false.into(), refused: false.into() };
        let _ = BLOBS.set(HashMap::from([(0x2000, vec![one("data.rpf", 0x8000)]), (0x300, vec![one("ttdb_ui.ttpf", 0x1_0000)])]));
        OPEN0.store(plain_open as *const () as usize, Release);
        READ0.store(plain_read as *const () as usize, Release);
        READ_FILE0.store(plain_file as *const () as usize, Release);
        READ_MANY0.store(plain_many as *const () as usize, Release);
        let mut stream = [0i32; 8];
        let s = stream.as_mut_ptr().cast::<c_void>();
        let data = GameFile { file: 0, bytes: DATA_RPF, time: 0, next: 0, table: std::ptr::null(), entries: 0 };
        let calls = || std::mem::take(&mut *CALLS.lock().unwrap());
        // Pieces of 0x1000 stored and 0x8000 unpacked, two to a range; the third is ours and comes from byte 4 of our file.
        let words = [word(0x1000, 0x8000); 4];
        let ranges = [Range { at: 0x10_0000, bytes: 0x1_0000 }, Range { at: 0x90_0000, bytes: 0x1_0000 }];
        let (lw, lr) = (Listed { first: words.as_ptr(), count: 4 }, Listed { first: ranges.as_ptr(), count: 2 });
        read_many(0, s, &data, 0, 1, &lr, &lw, 4);
        assert_eq!(calls(), [(0x1000, 0x10_8000, 0x8000), (4, 0x90_0000, 0x8000), (0x3000, 0x90_8000, 0x8000)]);
        // None of ours among them, another file, another size, memory: all as they were.
        read_many(0, s, &data, 0x8000, 0, &lr, &lw, 4);
        assert_eq!(calls(), [(0, 0, 0)]);
        read(0, s, &GameFile { bytes: 5, ..data }, 0x2000, 1, 0, word(0x1000, 0x8000), 4);
        read(0, s, &data, 0x2000, 1, 0, word(0x1000, 0x7000), 4);
        assert_eq!(calls(), [(0x2000, 1, 0x8000), (0x2000, 1, 0x7000)]);
        let from_memory = |on| unsafe { s.cast::<i32>().add(3).write(on) };
        from_memory(1);
        read(0, s, &data, 0x2000, 1, 0, word(0x1000, 0x8000), 4);
        assert_eq!(calls(), [(0x2000, 1, 0x8000)]);
        from_memory(0);
        // A packed file: before, ours, behind.
        let mut table = vec![0u64; TTDB_UI as usize];
        for (i, t) in table.iter_mut().enumerate() {
            *t = (i as u64 * 2 + 1) | 8 << 26 | (i as u64 * 16) << 30;
        }
        let ui = GameFile { file: 0, bytes: 0, time: 0, next: 0, table: table.as_ptr(), entries: TTDB_UI };
        read_file(0, s, &ui, 0, 0x100, 0, 0x3_0000);
        assert_eq!(calls(), [(0, 0x100, 0x1_0000), (4, 0x1_0100, 0x1_0000), (0x2_0000, 0x2_0100, 0x1_0000)]);
    }
}
