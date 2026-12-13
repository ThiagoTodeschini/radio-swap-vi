//! A stand-in for the mapped title: only big enough to hold the import slot.
#[no_mangle]
pub static mut ESPACO: [u64; 0xE0_0000] = [0; 0xE0_0000];
