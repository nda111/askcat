//! Where the sign-in is kept: config.json, the same place askcat-mcp reads (apps/mcp's `config_path`).
//! ASKCAT_CONFIG overrides it; ASKCAT_SERVER and ASKCAT_TOKEN, when both set, stand in for it without being written.

use serde_json::{json, Value};
use std::path::PathBuf;

#[derive(Clone, Debug)]
pub struct Config {
    pub server: String,
    pub token: String,
    pub model: String,
    /// what `askcat code` starts when it isn't told: opencode, claude or codex
    pub harness: String,
    /// whether OpenCode's sessions are sent to askcat web after each run in the terminal (sync.rs; `"sync": false` in the file: not)
    pub sync: bool,
}

impl Default for Config {
    fn default() -> Config {
        Config { server: String::new(), token: String::new(), model: String::new(), harness: String::new(), sync: true }
    }
}

impl Config {
    pub fn harness_or_default(&self) -> &str {
        if self.harness.is_empty() { "opencode" } else { &self.harness }
    }
}

pub fn path() -> PathBuf {
    if let Ok(p) = std::env::var("ASKCAT_CONFIG") {
        if !p.is_empty() {
            return PathBuf::from(p);
        }
    }
    let home = std::env::var_os(if cfg!(windows) { "USERPROFILE" } else { "HOME" }).map(PathBuf::from).unwrap_or_default();
    let base = if cfg!(windows) {
        std::env::var_os("APPDATA").map(PathBuf::from).unwrap_or_else(|| home.join("AppData").join("Roaming"))
    } else if cfg!(target_os = "macos") {
        home.join("Library").join("Application Support")
    } else {
        std::env::var_os("XDG_CONFIG_HOME").filter(|x| !x.is_empty()).map(PathBuf::from).unwrap_or_else(|| home.join(".config"))
    };
    base.join("askcat").join("config.json")
}

/// As the file has it, with nothing from the environment (to change one thing in it and write it back)
pub fn load_file() -> Config {
    let got: Value = std::fs::read_to_string(path()).ok().and_then(|t| serde_json::from_str(&t).ok()).unwrap_or(Value::Null);
    let s = |k: &str| got.get(k).and_then(Value::as_str).unwrap_or("").to_string();
    Config { server: s("server"), token: s("token"), model: s("model"), harness: s("harness"), sync: got.get("sync").and_then(Value::as_bool).unwrap_or(true) }
}

pub fn load() -> Config {
    let got: Value = std::fs::read_to_string(path()).ok().and_then(|t| serde_json::from_str(&t).ok()).unwrap_or(Value::Null);
    let s = |k: &str| got.get(k).and_then(Value::as_str).unwrap_or("").to_string();
    let mut c = Config { server: s("server"), token: s("token"), model: s("model"), harness: s("harness"), sync: got.get("sync").and_then(Value::as_bool).unwrap_or(true) };
    let (server, token) = (std::env::var("ASKCAT_SERVER").unwrap_or_default(), std::env::var("ASKCAT_TOKEN").unwrap_or_default());
    if !server.trim().is_empty() && !token.trim().is_empty() {
        c.server = server.trim().to_string();
        c.token = token.trim().to_string();
    }
    if let Ok(m) = std::env::var("ASKCAT_MODEL") {
        if !m.trim().is_empty() {
            c.model = m.trim().to_string();
        }
    }
    c.server = c.server.trim_end_matches('/').to_string();
    c
}

/// Written with only the owner able to read it (it holds the token)
pub fn save(c: &Config) -> Result<(), String> {
    let p = path();
    if let Some(dir) = p.parent() {
        std::fs::create_dir_all(dir).map_err(|e| format!("{}: {e}", dir.display()))?;
    }
    let text = serde_json::to_string_pretty(&json!({"server": c.server, "token": c.token, "model": c.model, "harness": c.harness, "sync": c.sync})).unwrap();
    let tmp = p.with_extension("json.part");
    {
        let mut o = std::fs::OpenOptions::new();
        o.write(true).create(true).truncate(true);
        #[cfg(unix)]
        {
            use std::os::unix::fs::OpenOptionsExt;
            o.mode(0o600);
        }
        use std::io::Write;
        let mut f = o.open(&tmp).map_err(|e| format!("{}: {e}", tmp.display()))?;
        f.write_all(text.as_bytes()).map_err(|e| e.to_string())?;
    }
    std::fs::rename(&tmp, &p).map_err(|e| format!("{}: {e}", p.display()))
}

pub fn forget() -> Result<(), String> {
    let mut c = load_file();
    c.token.clear();
    save(&c)
}
