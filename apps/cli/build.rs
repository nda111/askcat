// The repository's one version (root package.json), as ASKCAT_VERSION
fn main() {
    let path = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../package.json");
    println!("cargo:rerun-if-changed={}", path.display());
    let text = std::fs::read_to_string(&path).unwrap_or_default();
    let version = text
        .split("\"version\"")
        .nth(1)
        .and_then(|rest| rest.split('"').nth(1))
        .unwrap_or("0.0.0")
        .to_string();
    println!("cargo:rustc-env=ASKCAT_VERSION={version}");
}
