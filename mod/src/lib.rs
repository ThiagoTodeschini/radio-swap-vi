//! RadioSwap.dll: a native mod for VODKA, bogdy, Darner and other larp-family runners that load `mods\*.dll`.
//!
//! Classic engines map the title as `<runner>-image-<hash>.dll` and give it the console's DirectStorage.
//! Native ones run the title as the program itself and replace its file functions: see `native.rs`.
//!
//! Classic: the title reads its archives through the console's DirectStorage interface. This mod takes the
//! factory the runner gives the title, replaces two slots of its method table (open file, create
//! queue) and one of the queue's (enqueue request), and turns a read of a chunk the user replaced
//! into a read of the same size from memory. No game file is written and no runner file is changed.
//!
//! The replacements are the files `RadioSwap\<archive>@<offset>.rsz` beside this DLL: a u32 with the
//! plain size, then the zlib stream. Log: `RadioSwap\radioswap.log`.
#![allow(non_snake_case)]

use std::collections::HashMap;
use std::ffi::c_void;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, AtomicU64, AtomicUsize, Ordering::*};
use std::sync::{Mutex, OnceLock, RwLock};

mod native;

#[link(name = "kernel32")]
extern "system" {
    fn GetModuleHandleW(name: *const u16) -> *mut c_void;
    fn GetModuleFileNameW(module: *mut c_void, out: *mut u16, len: u32) -> u32;
    fn GetCurrentProcess() -> *mut c_void;
    fn K32EnumProcessModules(process: *mut c_void, out: *mut *mut c_void, bytes: u32, needed: *mut u32) -> i32;
    fn VirtualAlloc(at: *mut c_void, len: usize, kind: u32, protect: u32) -> *mut c_void;
    fn FlushInstructionCache(process: *mut c_void, at: *const c_void, len: usize) -> i32;
    fn VirtualProtect(at: *mut c_void, len: usize, protect: u32, old: *mut u32) -> i32;
    fn DisableThreadLibraryCalls(module: *mut c_void) -> i32;
}

/// Build 1.0.2.1 (Series X): where the title's import of `XCRDAPI.dll!DStorageGetFactory` is bound.
const IMPORT_RVA: usize = 0x679_3fb8;
const FACTORY: [u8; 16] = [
    0x11, 0x9d, 0x95, 0x62, 0x5f, 0xd4, 0x84, 0x48, 0xa0, 0xa3, 0xf7, 0x86, 0x2e, 0xa2, 0x43, 0xae,
];
const OPEN_FILE: usize = 4;
const CREATE_QUEUE: usize = 10;
const ENQUEUE: usize = 3;

const ZLIB: u64 = 1;
const BCPACK: u64 = 0xf << 1;
const MEMORY_SOURCE: u64 = 1 << 22;

#[repr(C)]
#[derive(Clone, Copy)]
struct Request {
    options: u64,
    destination: *mut c_void,
    page_offset: u64,
    destination_size: u32,
    source: *const c_void,
    offset: u64,
    source_size: u32,
    intermediate_size: u32,
    tag: u64,
    name: *const i8,
}

struct Blob {
    archive: String,
    path: PathBuf,
    plain: u32,
    data: Vec<u8>,
    served: AtomicBool,
    refused: AtomicBool,
}

impl Blob {
    /// Whether the title expects as many bytes as this has; it may not when another mod changed the same table
    /// after RadioSwap made its blocks. The log says which, once.
    fn fits(&self, offset: u64, expected: u32) -> bool {
        let ok = self.plain == expected;
        if !(if ok { &self.served } else { &self.refused }).swap(true, Relaxed) {
            let what = if ok { "served".to_owned() } else { format!("{} bytes where the game expects {expected}: original kept", self.plain) };
            log(&format!("{}@{offset} {what}", self.archive));
        }
        ok
    }
}

type GetFactory = extern "system" fn(*const [u8; 16], *mut *mut c_void) -> i32;
type Open = extern "system" fn(*mut c_void, *const u16, *const c_void, *mut *mut c_void) -> i32;
type Create = extern "system" fn(*mut c_void, *const c_void, *const c_void, *mut *mut c_void) -> i32;
type Enqueue = extern "system" fn(*mut c_void, *const Request);

static BLOBS: OnceLock<HashMap<u64, Vec<Blob>>> = OnceLock::new();
/// The title's open file objects that are archives with replacements. An address is checked again at
/// every open, so one reused for another file is forgotten.
static FILES: RwLock<Vec<(usize, String)>> = RwLock::new(Vec::new());
static OPEN0: AtomicUsize = AtomicUsize::new(0);
static CREATE0: AtomicUsize = AtomicUsize::new(0);
static ENQUEUE0: AtomicUsize = AtomicUsize::new(0);
static LOG: Mutex<Option<std::fs::File>> = Mutex::new(None);

fn log(text: &str) {
    if let Ok(mut log) = LOG.lock() {
        if let Some(f) = log.as_mut() {
            let _ = writeln!(f, "{text}");
        }
    }
}

fn load(dir: &Path) -> HashMap<u64, Vec<Blob>> {
    let mut out: HashMap<u64, Vec<Blob>> = HashMap::new();
    for e in std::fs::read_dir(dir).into_iter().flatten().flatten() {
        let name = e.file_name().to_string_lossy().to_ascii_lowercase();
        let Some((archive, offset)) = name.strip_suffix(".rsz").and_then(|n| n.rsplit_once('@')) else { continue };
        let Ok(offset) = offset.parse::<u64>() else { continue };
        match std::fs::read(e.path()) {
            Ok(b) if b.len() > 6 => {
                let plain = u32::from_le_bytes([b[0], b[1], b[2], b[3]]);
                out.entry(offset).or_default().push(Blob {
                    archive: archive.to_owned(),
                    path: e.path(),
                    plain,
                    data: b[4..].to_vec(),
                    served: AtomicBool::new(false),
                    refused: AtomicBool::new(false),
                });
            }
            _ => log(&format!("cannot read {name}")),
        }
    }
    out
}

/// Writes one slot of a method table. Returns what it held.
unsafe fn swap_slot(table: *mut usize, slot: usize, with: usize) -> Option<usize> {
    let at = table.add(slot);
    let old = at.read_volatile();
    if old == with {
        return None;
    }
    let mut protect = 0;
    if VirtualProtect(at.cast(), 8, 4, &mut protect) == 0 {
        log("VirtualProtect failed: nothing is replaced");
        return None;
    }
    Some((old, at.write_volatile(with), VirtualProtect(at.cast(), 8, protect, &mut protect)).0)
}

extern "system" fn open_file(this: *mut c_void, path: *const u16, iid: *const c_void, out: *mut *mut c_void) -> i32 {
    // SAFETY: the slot's own function, stored before the slot was written.
    let next: Open = unsafe { std::mem::transmute(OPEN0.load(Acquire)) };
    let hr = next(this, path, iid, out);
    if hr >= 0 && !path.is_null() && !out.is_null() {
        // SAFETY: the title's NUL-terminated path and the object just returned.
        let (name, file) = unsafe {
            let len = (0..).take_while(|&i| *path.add(i) != 0).count();
            (String::from_utf16_lossy(std::slice::from_raw_parts(path, len)), *out as usize)
        };
        let base = name.rsplit(['/', '\\', ':']).next().unwrap_or_default().to_ascii_lowercase();
        let ours = BLOBS.get().is_some_and(|b| b.values().flatten().any(|b| b.archive == base));
        let mut files = FILES.write().unwrap_or_else(|e| e.into_inner());
        files.retain(|f| f.0 != file);
        if ours {
            log(&format!("{base} opened"));
            files.push((file, base));
        }
    }
    hr
}

extern "system" fn create_queue(this: *mut c_void, desc: *const c_void, iid: *const c_void, out: *mut *mut c_void) -> i32 {
    // SAFETY: as above.
    let next: Create = unsafe { std::mem::transmute(CREATE0.load(Acquire)) };
    let hr = next(this, desc, iid, out);
    if hr >= 0 && !out.is_null() {
        static ONCE: Mutex<bool> = Mutex::new(false);
        let mut done = ONCE.lock().unwrap_or_else(|e| e.into_inner());
        if !*done {
            *done = true;
            // SAFETY: a COM object: its first word is its method table, shared by every queue.
            unsafe {
                let table = **out.cast::<*mut *mut usize>();
                ENQUEUE0.store(table.add(ENQUEUE).read_volatile(), Release);
                if swap_slot(table, ENQUEUE, enqueue as *const () as usize).is_some() {
                    log("queue hooked");
                }
            }
        }
    }
    hr
}

fn replaced(r: &Request) -> Option<Request> {
    if r.options & ZLIB == 0 || r.options & !(ZLIB | BCPACK) != 0 {
        return None;
    }
    let blobs = BLOBS.get()?.get(&r.offset)?;
    let files = FILES.read().unwrap_or_else(|e| e.into_inner());
    let archive = &files.iter().find(|f| f.0 == r.source as usize)?.1;
    let b = blobs.iter().find(|b| b.archive == *archive)?;
    if !b.fits(r.offset, r.destination_size) {
        return None;
    }
    Some(Request {
        options: ZLIB | MEMORY_SOURCE,
        source: b.data.as_ptr().cast(),
        offset: 0,
        source_size: b.data.len() as u32,
        intermediate_size: 0,
        ..*r
    })
}

extern "system" fn enqueue(this: *mut c_void, request: *const Request) {
    // SAFETY: as above.
    let next: Enqueue = unsafe { std::mem::transmute(ENQUEUE0.load(Acquire)) };
    // SAFETY: the title's request (null tolerated).
    match unsafe { request.as_ref() }.and_then(replaced) {
        Some(new) => next(this, &new),
        None => next(this, request),
    }
}

fn module_path(m: *mut c_void) -> PathBuf {
    let mut b = [0u16; 2048];
    // SAFETY: a buffer of the length given.
    let n = unsafe { GetModuleFileNameW(m, b.as_mut_ptr(), b.len() as u32) };
    PathBuf::from(String::from_utf16_lossy(&b[..n as usize]))
}

/// SizeOfImage of a mapped module.
unsafe fn image_size(base: usize) -> usize {
    let pe = base + (*((base + 0x3c) as *const u32)) as usize;
    *((pe + 24 + 56) as *const u32) as usize
}

/// The title's mapped image: the runner writes it as `larp-image-<hash>.dll`.
fn title(known: &mut Vec<usize>) -> Option<usize> {
    let mut mods = [std::ptr::null_mut(); 1024];
    let mut need = 0;
    // SAFETY: a buffer of the size given.
    if unsafe { K32EnumProcessModules(GetCurrentProcess(), mods.as_mut_ptr(), 8 * 1024, &mut need) } == 0 {
        return None;
    }
    for &m in &mods[..(need as usize / 8).min(1024)] {
        if known.contains(&(m as usize)) {
            continue;
        }
        let path = module_path(m);
        let name = path.file_name().unwrap_or_default().to_string_lossy().to_ascii_lowercase();
        // SAFETY: a module just listed.
        if name.contains("-image-") && unsafe { image_size(m as usize) } > IMPORT_RVA + 8 {
            return Some(m as usize);
        }
        known.push(m as usize);
    }
    None
}

fn run(dll: usize) {
    let path = module_path(dll as *mut c_void);
    let dir = path.parent().unwrap_or(Path::new(".")).join("RadioSwap");
    if let Ok(mut l) = LOG.lock() {
        *l = std::fs::File::create(dir.join("radioswap.log")).ok();
    }
    let blobs = load(&dir);
    let n: usize = blobs.values().map(Vec::len).sum();
    log(&format!("RadioSwap {}: {n} replacement(s)", env!("CARGO_PKG_VERSION")));
    if n == 0 || BLOBS.set(blobs).is_err() {
        return;
    }
    // SAFETY: the running exe's own image.
    if let Some(base) = unsafe { native::program() } {
        return native::run(base);
    }
    let tick = std::time::Duration::from_millis(1);
    let mut known = Vec::new();
    let base = loop {
        if let Some(b) = title(&mut known) {
            break b;
        }
        std::thread::sleep(tick);
    };
    // SAFETY: the running exe's own image.
    let (host, host_size) = unsafe {
        let h = GetModuleHandleW(std::ptr::null()) as usize;
        (h, image_size(h))
    };
    // Bound once the slot points into the runner: the title has run no code yet.
    let get = (0..60_000).find_map(|_| {
        // SAFETY: inside the mapped image.
        let v = unsafe { ((base + IMPORT_RVA) as *const usize).read_volatile() };
        if v > host && v < host + host_size {
            return Some(v);
        }
        std::thread::sleep(tick);
        None
    });
    let Some(get) = get else {
        log("the game's DirectStorage import was not found: is this build 1.0.2.1?");
        return;
    };
    // SAFETY: the runner's DStorageGetFactory, and the object it returns.
    unsafe {
        let get: GetFactory = std::mem::transmute(get);
        let mut factory: *mut c_void = std::ptr::null_mut();
        if get(&FACTORY, &mut factory) < 0 || factory.is_null() {
            log("no DirectStorage factory: nothing is replaced");
            return;
        }
        let table = *factory.cast::<*mut usize>();
        OPEN0.store(table.add(OPEN_FILE).read_volatile(), Release);
        CREATE0.store(table.add(CREATE_QUEUE).read_volatile(), Release);
        swap_slot(table, OPEN_FILE, open_file as *const () as usize);
        swap_slot(table, CREATE_QUEUE, create_queue as *const () as usize);
    }
    log("factory hooked");
}

#[no_mangle]
extern "system" fn DllMain(dll: *mut c_void, reason: u32, _: *mut c_void) -> i32 {
    if reason == 1 {
        // SAFETY: our own module.
        unsafe { DisableThreadLibraryCalls(dll) };
        let dll = dll as usize;
        let _ = std::thread::Builder::new().name("radioswap".into()).spawn(move || run(dll));
    }
    1
}
