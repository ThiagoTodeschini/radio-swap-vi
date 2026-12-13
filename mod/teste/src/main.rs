//! Plays the runner: args = RadioSwap.dll, the stand-in image, an archive name, an offset, a plain size, an out file.
use std::ffi::c_void;
use std::sync::Mutex;
extern "system" { fn LoadLibraryW(n: *const u16) -> *mut c_void; fn VirtualProtect(a: *mut c_void, n: usize, p: u32, o: *mut u32) -> i32; }
#[repr(C)] #[derive(Clone, Copy)]
struct Request { options: u64, dest: usize, page: u64, dest_size: u32, source: usize, offset: u64, source_size: u32, mid: u32, tag: u64, name: usize }
#[repr(transparent)] struct T([usize; 16]); 
static SEEN: Mutex<Vec<(u64, usize, u64, u32)>> = Mutex::new(Vec::new());
#[repr(C)] struct Obj { table: *const usize, id: u64 }
fn f(p: *const ()) -> usize { p as usize }
extern "system" fn none() {}
extern "system" fn open(_: *mut c_void, _: *const u16, _: usize, out: *mut *mut Obj) -> i32 { unsafe { *out = Box::into_raw(Box::new(Obj { table: std::ptr::null(), id: 7 })) }; 0 }
extern "system" fn enqueue(_: *mut Obj, r: *const Request) { let r = unsafe { *r }; SEEN.lock().unwrap().push((r.options, r.source, r.offset, r.source_size)); }
extern "system" fn create(_: *mut c_void, _: usize, _: usize, out: *mut *mut Obj) -> i32 {
    static Q: std::sync::OnceLock<usize> = std::sync::OnceLock::new();
    let t = *Q.get_or_init(|| { let mut v = [f(none as *const ()); 12]; v[3] = f(enqueue as *const ()); Box::leak(Box::new(v)).as_ptr() as usize });
    unsafe { *out = Box::into_raw(Box::new(Obj { table: t as _, id: 1 })) }; 0 }
extern "system" fn get(iid: *const [u8; 16], out: *mut *mut Obj) -> i32 {
    static F: std::sync::OnceLock<usize> = std::sync::OnceLock::new();
    assert_eq!(unsafe { (*iid)[0] }, 0x11);
    let o = *F.get_or_init(|| { let mut v = [f(none as *const ()); 16]; v[4] = f(open as *const ()); v[10] = f(create as *const ());
        let t = Box::leak(Box::new(T(v))); Box::into_raw(Box::new(Obj { table: t.0.as_ptr(), id: 0 })) as usize });
    unsafe { *out = o as _ }; 0 }
fn w(s: &str) -> Vec<u16> { s.encode_utf16().chain([0]).collect() }
unsafe fn slot(o: *mut Obj, n: usize) -> usize { (*o).table.add(n).read_volatile() }
fn main() {
    let a: Vec<String> = std::env::args().collect();
    let (off, size): (u64, u32) = (a[4].parse().unwrap(), a[5].parse().unwrap());
    unsafe {
        assert!(!LoadLibraryW(w(&a[1]).as_ptr()).is_null(), "mod");
        std::thread::sleep(std::time::Duration::from_millis(200));
        let img = LoadLibraryW(w(&a[2]).as_ptr()) as usize; assert!(img != 0, "image");
        std::thread::sleep(std::time::Duration::from_millis(50));
        let s = (img + 0x679_3fb8) as *mut usize; let mut o = 0; assert!(VirtualProtect(s.cast(), 8, 4, &mut o) != 0); s.write_volatile(f(get as *const ()));
        for rva in [0x679_3900usize, 0x679_3970] { let s = (img + rva) as *mut usize; VirtualProtect(s.cast(), 8, 4, &mut o); s.write_volatile(f(none as *const ())); }
        let mut fac = std::ptr::null_mut(); let id = [0x11u8; 16]; get(&id, &mut fac);
        let t0 = std::time::Instant::now();
        while slot(fac, 10) == f(create as *const ()) { assert!(t0.elapsed().as_secs() < 5, "never hooked"); std::thread::yield_now(); }
        println!("hooked after {:?}", t0.elapsed());
        let open: extern "system" fn(*mut Obj, *const u16, usize, *mut *mut Obj) -> i32 = std::mem::transmute(slot(fac, 4));
        let create: extern "system" fn(*mut Obj, usize, usize, *mut *mut Obj) -> i32 = std::mem::transmute(slot(fac, 10));
        let (mut fa, mut fb, mut q) = (std::ptr::null_mut(), std::ptr::null_mut(), std::ptr::null_mut());
        open(fac, w(&format!("G:\\x\\{}", a[3])).as_ptr(), 0, &mut fa); open(fac, w("G:\\other.rpf").as_ptr(), 0, &mut fb); create(fac, 0, 0, &mut q);
        let enq: extern "system" fn(*mut Obj, *const Request) = std::mem::transmute(slot(q, 3));
        let r = Request { options: 1, dest: 0x1000, page: 0, dest_size: size, source: fa as usize, offset: off, source_size: 99, mid: 0, tag: 0, name: 0 };
        for x in [r, Request { source: fb as usize, ..r }, Request { offset: off + 1, ..r }, Request { dest_size: size - 1, ..r }, Request { options: 0, ..r }] { enq(q, &x); }
        let seen = SEEN.lock().unwrap(); assert_eq!(seen.len(), 5);
        assert_eq!(seen[0].0, 1 | 1 << 22); assert_eq!(seen[0].2, 0);
        for x in &seen[1..] { assert!(x.0 & 1 << 22 == 0 && x.3 == 99, "touched a request it should not"); }
        std::fs::write(&a[6], std::slice::from_raw_parts(seen[0].1 as *const u8, seen[0].3 as usize)).unwrap();
        println!("ok: only the right request was replaced");
    }
}
