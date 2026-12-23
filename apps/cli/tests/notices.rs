//! THIRD_PARTY_CRATES.txt (the crates the program is linked with, and their licences) is as tools/crate_notices.py writes it from
//! Cargo.lock: a crate added or moved on without the file written again fails here.
use std::process::Command;

#[test]
fn the_crates_licences_are_written_for_this_lock() {
    let root = concat!(env!("CARGO_MANIFEST_DIR"), "/../..");
    let out = Command::new("python3").arg(format!("{root}/tools/crate_notices.py")).arg("--check").output().expect("python3");
    assert!(out.status.success(), "{}{}", String::from_utf8_lossy(&out.stdout), String::from_utf8_lossy(&out.stderr));
}
