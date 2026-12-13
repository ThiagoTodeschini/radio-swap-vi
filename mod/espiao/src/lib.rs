//! Development aid: writes which parts of audio.rpf the title reads, and when, to `EspiaoAudio.csv`
//! beside the DLL (milliseconds of local day, offset, length, route). Changes nothing.
#![allow(non_snake_case)]
use std::ffi::c_void;
use std::io::Write;
use std::path::PathBuf;
use std::sync::atomic::{AtomicUsize, Ordering::*};
use std::sync::{Mutex, RwLock};

#[link(name = "kernel32")]
extern "system" {
    fn GetModuleHandleW(name: *const u16) -> *mut c_void;
    fn GetModuleFileNameW(module: *mut c_void, out: *mut u16, len: u32) -> u32;
    fn GetCurrentProcess() -> *mut c_void;
    fn K32EnumProcessModules(process: *mut c_void, out: *mut *mut c_void, bytes: u32, needed: *mut u32) -> i32;
    fn VirtualProtect(at: *mut c_void, len: usize, protect: u32, old: *mut u32) -> i32;
    fn GetLocalTime(out: *mut [u16; 8]);
    fn DisableThreadLibraryCalls(module: *mut c_void) -> i32;
}

/// Build 1.0.2.1 (Series X): where the title's import of `XCRDAPI.dll!DStorageGetFactory` is bound.
const IMPORT_RVA: usize = 0x679_3fb8;
const CREATE_RVA: usize = 0x679_3900;
const READ_RVA: usize = 0x679_3970;
const FACTORY: [u8; 16] = [
    0x11, 0x9d, 0x95, 0x62, 0x5f, 0xd4, 0x84, 0x48, 0xa0, 0xa3, 0xf7, 0x86, 0x2e, 0xa2, 0x43, 0xae,
];
const OPEN_FILE: usize = 4;
const CREATE_QUEUE: usize = 10;
const ENQUEUE: usize = 3;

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

type GetFactory = extern "system" fn(*const [u8; 16], *mut *mut c_void) -> i32;
type Open = extern "system" fn(*mut c_void, *const u16, *const c_void, *mut *mut c_void) -> i32;
type Create = extern "system" fn(*mut c_void, *const c_void, *const c_void, *mut *mut c_void) -> i32;
type Enqueue = extern "system" fn(*mut c_void, *const Request);

type CreateFile = extern "system" fn(*const u16, u32, u32, *const c_void, u32, u32, *mut c_void) -> *mut c_void;
type ReadFile = extern "system" fn(*mut c_void, *mut c_void, u32, *mut u32, *mut u64) -> i32;
static FILES: RwLock<Vec<usize>> = RwLock::new(Vec::new());
static OPEN0: AtomicUsize = AtomicUsize::new(0);
static CREATE0: AtomicUsize = AtomicUsize::new(0);
static ENQUEUE0: AtomicUsize = AtomicUsize::new(0);
static CREATEF0: AtomicUsize = AtomicUsize::new(0);
static READ0: AtomicUsize = AtomicUsize::new(0);
static LOG: Mutex<Option<std::io::BufWriter<std::fs::File>>> = Mutex::new(None);

fn log(text: &str) {
    let mut t = [0u16; 8];
    // SAFETY: a SYSTEMTIME is eight u16.
    unsafe { GetLocalTime(&mut t) };
    if let Ok(mut l) = LOG.lock() {
        if let Some(f) = l.as_mut() {
            let _ = writeln!(f, "{:02}:{:02}:{:02}.{:03},{text}", t[4], t[5], t[6], t[7]);
        }
    }
}

fn note(path: *const u16, file: usize, how: &str) {
    if path.is_null() {
        return;
    }
    // SAFETY: the title's NUL-terminated path.
    let name = unsafe {
        let len = (0..).take_while(|&i| *path.add(i) != 0).count();
        String::from_utf16_lossy(std::slice::from_raw_parts(path, len)).to_ascii_lowercase()
    };
    let mut files = FILES.write().unwrap_or_else(|e| e.into_inner());
    files.retain(|f| *f != file);
    if name.ends_with("audio.rpf") {
        files.push(file);
        drop(files);
        log(&format!("open,{how},{file:#x}"));
    }
}

fn ours(file: usize) -> bool {
    FILES.read().unwrap_or_else(|e| e.into_inner()).contains(&file)
}

extern "system" fn create_file(p: *const u16, a: u32, s: u32, sec: *const c_void, d: u32, fl: u32, t: *mut c_void) -> *mut c_void {
    let next: CreateFile = unsafe { std::mem::transmute(CREATEF0.load(Acquire)) };
    let h = next(p, a, s, sec, d, fl, t);
    if h as isize != -1 {
        note(p, h as usize, "file");
    }
    h
}

extern "system" fn read_file(h: *mut c_void, b: *mut c_void, n: u32, r: *mut u32, o: *mut u64) -> i32 {
    if ours(h as usize) {
        // SAFETY: OVERLAPPED: the offset is its third u64.
        let at = if o.is_null() { -1 } else { unsafe { *o.add(2) as i64 } };
        log(&format!("{at},{n},file"));
    }
    let next: ReadFile = unsafe { std::mem::transmute(READ0.load(Acquire)) };
    next(h, b, n, r, o)
}

extern "system" fn open_file(this: *mut c_void, path: *const u16, iid: *const c_void, out: *mut *mut c_void) -> i32 {
    let next: Open = unsafe { std::mem::transmute(OPEN0.load(Acquire)) };
    let hr = next(this, path, iid, out);
    if hr >= 0 && !out.is_null() {
        note(path, unsafe { *out } as usize, "dstorage");
    }
    hr
}

extern "system" fn enqueue(this: *mut c_void, request: *const Request) {
    if let Some(r) = unsafe { request.as_ref() } {
        if r.options & MEMORY_SOURCE == 0 && ours(r.source as usize) {
            log(&format!("{},{},dstorage", r.offset, r.source_size));
        }
    }
    let next: Enqueue = unsafe { std::mem::transmute(ENQUEUE0.load(Acquire)) };
    next(this, request)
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
    let path = module_path(dll as *mut c_void).with_extension("csv");
    if let Ok(mut l) = LOG.lock() {
        *l = std::fs::File::create(path).ok().map(std::io::BufWriter::new);
    }
    let tick = std::time::Duration::from_millis(1);
    let mut known = Vec::new();
    let base = loop {
        if let Some(b) = title(&mut known) {
            break b;
        }
        std::thread::sleep(tick);
    };
    unsafe {
        let h = GetModuleHandleW(std::ptr::null()) as usize;
        let end = h + image_size(h);
        let slot = |rva: usize| (base + rva) as *mut usize;
        let bound = |rva: usize| { let v = slot(rva).read_volatile(); v > h && v < end };
        while !(bound(IMPORT_RVA) && bound(CREATE_RVA) && bound(READ_RVA)) {
            std::thread::sleep(tick);
        }
        CREATEF0.store(slot(CREATE_RVA).read_volatile(), Release);
        READ0.store(slot(READ_RVA).read_volatile(), Release);
        swap_slot(slot(0), READ_RVA / 8, read_file as *const () as usize);
        swap_slot(slot(0), CREATE_RVA / 8, create_file as *const () as usize);
        let get: GetFactory = std::mem::transmute(slot(IMPORT_RVA).read_volatile());
        let mut factory: *mut c_void = std::ptr::null_mut();
        if get(&FACTORY, &mut factory) >= 0 && !factory.is_null() {
            let table = *factory.cast::<*mut usize>();
            OPEN0.store(table.add(OPEN_FILE).read_volatile(), Release);
            CREATE0.store(table.add(CREATE_QUEUE).read_volatile(), Release);
            swap_slot(table, OPEN_FILE, open_file as *const () as usize);
            swap_slot(table, CREATE_QUEUE, create_queue as *const () as usize);
        }
    }
    log("hooked");
    loop {
        std::thread::sleep(std::time::Duration::from_secs(2));
        if let Ok(mut l) = LOG.lock() {
            if let Some(f) = l.as_mut() {
                let _ = f.flush();
            }
        }
    }
}

#[no_mangle]
extern "system" fn DllMain(dll: *mut c_void, reason: u32, _: *mut c_void) -> i32 {
    if reason == 1 {
        // SAFETY: our own module.
        unsafe { DisableThreadLibraryCalls(dll) };
        let dll = dll as usize;
        let _ = std::thread::Builder::new().name("espiao".into()).spawn(move || run(dll));
    }
    1
}
