//! `askcat code` (and plain `askcat`, which is `askcat code --with opencode`): a coding agent of the person's choice, started with
//! askcat-mcp (askcat's tools), none of them bundled:
//! - OpenCode (MIT): also with the askcat server as its model provider (its OpenAI-compatible endpoint: the account's models, the keys
//!   staying on the server). Its setup is given for this run only (OPENCODE_CONFIG_CONTENT, over the person's own), and OpenCode runs with
//!   a private server of its own (--standalone), which reads that environment. `--web`: `opencode serve` instead (OpenCode's web
//!   screen, 2.x), on 127.0.0.1:8096 (or --port) in the folder given, with a password made for the run (OPENCODE_PASSWORD).
//!   `-c` is OpenCode's own (--continue: its last session); `-r SESSION` is made its --session (OpenCode 2.6.7 has no flag to pick one).
//! - Claude Code: askcat-mcp given for this run only (--mcp-config); the models are Claude's, with Claude Code's own sign-in.
//! - Codex: askcat-mcp given for this run only (-c mcp_servers.askcat…), and the askcat server as its model provider by OpenAI's
//!   Responses API (/v1/responses), with the model's context window as the server says it, so Codex knows how much it may send;
//!   `--own-model`: Codex's own models, with its own sign-in.
//!
//! askcat never touches Claude Code's or Codex's sign-in, accounts or tokens, nor anyone's settings files. The askcat token goes only
//! in the environment (ASKCAT_TOKEN), never on the command line or in a file.
//! The CSW Studio skill (how to use askcat-mcp's tools well: askcat_server/bundled/csw-studio/SKILL.md) is put for the run where the
//! harness reads a project's skills, in the working folder: never over a file or folder that's there already, and taken away after
//! the run if it's still as it was put (`--no-skill`: not put).

use crate::api::Api;
use crate::config::Config;
use serde_json::{json, Map, Value};
use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::atomic::{AtomicBool, Ordering};

/// The CSW Studio skill, as askcat-web's Settings gives it too
pub const SKILL: &str = include_str!("../../plugin/askcat_server/bundled/csw-studio/SKILL.md");
/// A harness is running: Ctrl+C is its own (main.rs leaves it to it, and askcat tidies up once it has ended)
pub static RUNNING: AtomicBool = AtomicBool::new(false);
/// While OpenCode's sessions are sent after its run (sync.rs): Ctrl+C ends askcat with OpenCode's own exit code, never another
pub static SYNCING: AtomicBool = AtomicBool::new(false);
pub static EXIT: std::sync::atomic::AtomicI32 = std::sync::atomic::AtomicI32::new(0);

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Harness {
    OpenCode,
    Claude,
    Codex,
}

impl Harness {
    #[cfg(test)]
    pub const ALL: [Harness; 3] = [Harness::OpenCode, Harness::Claude, Harness::Codex];

    pub fn parse(s: &str) -> Option<Harness> {
        match s.to_ascii_lowercase().as_str() {
            "opencode" => Some(Harness::OpenCode),
            "claude" | "claude-code" => Some(Harness::Claude),
            "codex" => Some(Harness::Codex),
            _ => None,
        }
    }

    pub fn id(self) -> &'static str {
        match self {
            Harness::OpenCode => "opencode",
            Harness::Claude => "claude",
            Harness::Codex => "codex",
        }
    }

    fn title(self) -> &'static str {
        match self {
            Harness::OpenCode => "OpenCode",
            Harness::Claude => "Claude Code",
            Harness::Codex => "Codex",
        }
    }

    /// (its executable's name, the variable that names another)
    fn exe(self) -> (&'static str, &'static str) {
        match self {
            Harness::OpenCode => ("opencode", "ASKCAT_OPENCODE"),
            Harness::Claude => ("claude", "ASKCAT_CLAUDE"),
            Harness::Codex => ("codex", "ASKCAT_CODEX"),
        }
    }

    /// Each one's official ways to install it
    /// Where it reads a project's skills, from the working folder (Claude Code: .claude/skills; OpenCode: .opencode/skills; Codex: .agents/skills)
    pub fn skills_dir(self) -> &'static str {
        match self {
            Harness::OpenCode => ".opencode/skills",
            Harness::Claude => ".claude/skills",
            Harness::Codex => ".agents/skills",
        }
    }

    fn install(self) -> &'static str {
        match self {
            Harness::OpenCode => "  macOS, Linux:  curl -fsSL https://opencode.ai/v2/install | bash
  Homebrew:      brew install anomalyco/tap/opencode-v2
  npm (any OS):  npm install -g @opencode/cli
  More: https://opencode.ai/docs/",
            Harness::Claude => "  macOS, Linux:  curl -fsSL https://claude.ai/install.sh | bash
  Windows:       irm https://claude.ai/install.ps1 | iex
  npm (any OS):  npm install -g @anthropic-ai/claude-code
  More: https://code.claude.com/docs",
            Harness::Codex => "  npm (any OS):  npm install -g @openai/codex
  More: https://github.com/openai/codex",
        }
    }

    pub fn find(self) -> Option<PathBuf> {
        let (name, var) = self.exe();
        match std::env::var(var) {
            Ok(p) if !p.is_empty() => Some(PathBuf::from(p)).filter(|p| is_exe(p)),
            _ => which(name),
        }
    }
}

/// An executable by its name on PATH (with Windows' endings)
pub fn which(name: &str) -> Option<PathBuf> {
    let path = std::env::var_os("PATH")?;
    let ends: Vec<String> = if cfg!(windows) {
        std::env::var("PATHEXT").unwrap_or(".EXE;.CMD;.BAT".into()).split(';').map(|e| e.to_lowercase()).chain([String::new()]).collect()
    } else {
        vec![String::new()]
    };
    for dir in std::env::split_paths(&path) {
        for e in &ends {
            let p = dir.join(format!("{name}{e}"));
            if is_exe(&p) {
                return Some(p);
            }
        }
    }
    None
}

fn is_exe(p: &Path) -> bool {
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        p.is_file() && p.metadata().map(|m| m.permissions().mode() & 0o111 != 0).unwrap_or(false)
    }
    #[cfg(not(unix))]
    {
        p.is_file()
    }
}

/// How askcat-mcp is started: ASKCAT_MCP (a command line, split at spaces), else `askcat-mcp` on PATH, else uv's `uvx askcat-mcp`
/// when ASKCAT_MCP_FROM says where its package is (a wheel, a folder); none: the agent starts without it, and that's said
pub fn mcp_command() -> Option<Vec<String>> {
    if let Ok(c) = std::env::var("ASKCAT_MCP") {
        let parts: Vec<String> = c.split_whitespace().map(String::from).collect();
        if !parts.is_empty() {
            return Some(parts);
        }
    }
    if let Some(p) = which("askcat-mcp") {
        return Some(vec![p.to_string_lossy().into_owned()]);
    }
    match (std::env::var("ASKCAT_MCP_FROM"), which("uvx")) {
        (Ok(from), Some(uvx)) if !from.is_empty() => Some(vec![uvx.to_string_lossy().into_owned(), "--from".into(), from, "askcat-mcp".into()]),
        _ => None,
    }
}

/// OpenCode's setup for this run (its config.json schema, OpenCode 2): the provider `askcat`, its models, the model, askcat-mcp
pub fn opencode_setup(c: &Config, models: &[Value], mcp: Option<&[String]>) -> Value {
    let mut listed = Map::new();
    for m in models {
        if let Some(id) = m["id"].as_str() {
            let name = m["name"].as_str().filter(|n| !n.is_empty()).unwrap_or(id);
            listed.insert(id.to_string(), json!({"name": format!("{name} (askcat)")}));
        }
    }
    let chosen = pick_model(c, models);
    let mut out = json!({
        "$schema": "https://opencode.ai/config.json",
        "providers": {"askcat": {
            "name": "askcat",
            "package": "@opencode/ai/providers/openai-compatible",
            "env": ["ASKCAT_TOKEN"],
            "settings": {"baseURL": format!("{}/api/askcat/v1", c.server), "apiKey": "{env:ASKCAT_TOKEN}"},
            "models": listed,
        }},
    });
    if let Some(m) = chosen {
        out["model"] = json!(format!("askcat/{m}"));
    }
    if let Some(cmd) = mcp {
        out["mcp"] = json!({"servers": {"askcat": {
            "type": "local", "command": cmd,
            "environment": {"ASKCAT_SERVER": c.server, "ASKCAT_TOKEN": "{env:ASKCAT_TOKEN}"},
            "timeout": {"execution": 900000},
        }}});
    }
    out
}

/// Claude Code's --mcp-config for this run (its env's ${ASKCAT_TOKEN} filled in by Claude Code from its own environment)
pub fn claude_setup(c: &Config, mcp: &[String]) -> Value {
    json!({"mcpServers": {"askcat": {"type": "stdio", "command": mcp[0], "args": &mcp[1..],
        "env": {"ASKCAT_SERVER": c.server, "ASKCAT_TOKEN": "${ASKCAT_TOKEN}"}}}})
}

/// Room left for the answer below the context window when Codex compacts its conversation: as askcat leaves it in its own chats (8192,
/// at most a quarter of the window)
const ANSWER_ROOM: u64 = 8192;

/// Codex's -c overrides for this run (TOML values; the token passed through from the environment by name, not written): askcat-mcp, and
/// with `model` (not --own-model), the askcat server as its model provider by the Responses API; with `window`, the model's context
/// window as /v1/models says it (Codex knows no askcat model by itself: without it, it says "Model metadata … not found" and guesses),
/// and the point where it compacts its conversation, room for the answer left
pub fn codex_setup(c: &Config, mcp: Option<&[String]>, model: Option<&str>, window: Option<u64>) -> Vec<String> {
    let s = |x: &str| serde_json::to_string(x).unwrap(); // (a JSON string is a TOML basic string)
    let mut out = vec![];
    if let Some(m) = model {
        out.extend([
            "model_provider=\"askcat\"".to_string(),
            "model_providers.askcat.name=\"askcat\"".to_string(),
            format!("model_providers.askcat.base_url={}", s(&format!("{}/api/askcat/v1", c.server))),
            "model_providers.askcat.env_key=\"ASKCAT_TOKEN\"".to_string(),
            "model_providers.askcat.wire_api=\"responses\"".to_string(),
            format!("model={}", s(m)),
        ]);
        if let Some(n) = window.filter(|n| *n > 0) {
            out.push(format!("model_context_window={n}"));
            let room = ANSWER_ROOM.min(n / 4);
            if n > room {
                out.push(format!("model_auto_compact_token_limit={}", n - room));
            }
        }
    }
    if let Some(mcp) = mcp {
        out.extend([
            format!("mcp_servers.askcat.command={}", s(&mcp[0])),
            format!("mcp_servers.askcat.args=[{}]", mcp[1..].iter().map(|a| s(a)).collect::<Vec<_>>().join(",")),
            format!("mcp_servers.askcat.env={{ASKCAT_SERVER={}}}", s(&c.server)),
            "mcp_servers.askcat.env_vars=[\"ASKCAT_TOKEN\"]".to_string(),
            "mcp_servers.askcat.tool_timeout_sec=900".to_string(),
        ]);
    }
    out
}

/// The askcat model used when none is named, as askcat-web picks one: the remembered default (`askcat model`, ASKCAT_MODEL) if it's still
/// there; else the server's default (marked `default` in /v1/models: the admin's choice, else the first of the server's own models that
/// takes pictures and sound, gemma4:e4b say, never the light model by itself); else the first that isn't a picture model
pub fn pick_model(c: &Config, models: &[Value]) -> Option<String> {
    let usable: Vec<&Value> = models.iter().filter(|m| m["image"] != json!(true) && m["id"].is_string()).collect(); // (not a picture model)
    let has = |id: &str| usable.iter().any(|m| m["id"] == id);
    if !c.model.is_empty() && has(&c.model) {
        return Some(c.model.clone());
    }
    usable.iter().find(|m| m["default"] == json!(true)).or(usable.first()).and_then(|m| m["id"].as_str()).map(String::from)
}

/// A model's context window as /v1/models says it (None: not known)
fn window_of(models: &[Value], id: &str) -> Option<u64> {
    models.iter().find(|m| m["id"] == id).and_then(|m| m["context_window"].as_u64())
}

/// The skill put for one run: the file, and the folders made for it (to go again after, innermost first)
#[derive(Debug, PartialEq)]
pub struct Placed {
    pub file: PathBuf,
    made: Vec<PathBuf>,
}

/// The skill, put at <dir>/<harness's skills>/csw-studio/SKILL.md. Err: why not (something of the person's is there; it couldn't be written)
pub fn place_skill(dir: &Path, h: Harness) -> Result<Placed, String> {
    let at = dir.join(h.skills_dir()).join("csw-studio");
    let file = at.join("SKILL.md");
    if at.symlink_metadata().is_ok() {
        return Err(format!("{} is there already: left as it is", at.display()));
    }
    let mut made = vec![];
    let mut up = at.clone();
    while up != dir && up.symlink_metadata().is_err() {
        made.push(up.clone());
        if !up.pop() {
            break;
        }
    }
    if let Err(e) = std::fs::create_dir_all(&at) {
        return Err(format!("{}: {e}", at.display()));
    }
    // (new, never over anything: a file that came meanwhile is left alone)
    let written = std::fs::OpenOptions::new().write(true).create_new(true).open(&file).and_then(|mut f| std::io::Write::write_all(&mut f, SKILL.as_bytes()));
    if let Err(e) = written {
        let p = Placed { file: PathBuf::new(), made };
        p.take_away();
        return Err(format!("{}: {e}", file.display()));
    }
    Ok(Placed { file, made })
}

impl Placed {
    /// Gone again, if it's as it was put: the folders made for it too, where nothing else is in them
    pub fn take_away(&self) {
        if !self.file.as_os_str().is_empty() && std::fs::read_to_string(&self.file).is_ok_and(|x| x == SKILL) {
            let _ = std::fs::remove_file(&self.file);
        }
        for d in &self.made {
            let _ = std::fs::remove_dir(d); // (only an empty one goes)
        }
    }
}

const USE: &str = "askcat code [--with opencode|claude|codex] [--model MODEL] [--own-model] [--no-skill] [--no-sync] [--print-setup] [THEIR OWN ARGUMENTS…]
askcat code --with opencode --web [--port 8096] [DIR]   OpenCode's web screen (its server, on 127.0.0.1 only, with a password made for the run)
  --model: the askcat model OpenCode or Codex runs on (else your default: `askcat model`, else the server's)
  --own-model: Codex on its own models and sign-in (else on your askcat models)
  --no-skill: don't put the CSW Studio skill (how to use askcat's tools) where the harness reads this folder's skills for the run
  --no-sync: after this OpenCode run, don't send its sessions to askcat web's list (\"In the terminal\")
askcat code --sync on|off      whether OpenCode's sessions are sent to askcat web after each run in the terminal (now: {sync}): their
  titles, times, the folder's last name and their words (each tool as one line, no file and no tool output); never the folder's path
  With OpenCode: -c, --continue its last session; -r, --resume SESSION one by its id (OpenCode's --session; it has no flag to pick
  one: `askcat session list` lists them). With Claude Code or Codex, their own arguments are theirs.
askcat code --default opencode|claude|codex      the one used when --with isn't given (now: {now})
Plain `askcat` is `askcat code --with opencode`.";

fn usage(c: &Config) -> String {
    USE.replace("{now}", c.harness_or_default()).replace("{sync}", if c.sync { "on" } else { "off" })
}

/// OpenCode's arguments with askcat's `-r` / `--resume SESSION` made OpenCode's own `--session SESSION` (OpenCode 2.6.7: --continue/-c
/// and --session/-s ID; no flag that lets the person pick a session). Without a session id: Err, said plainly. Everything else as it was.
pub fn opencode_resume(args: &[String]) -> Result<Vec<String>, String> {
    let none = "-r: OpenCode has no flag to pick a session to go on with (it has -c, --continue for its last one, and --session ID). List \
                yours with `askcat session list` (OpenCode's own, in the project's folder), then: askcat -r SESSION_ID. Or pick one inside OpenCode.";
    let mut out = vec![];
    let mut it = args.iter();
    while let Some(a) = it.next() {
        match a.as_str() {
            "-r" | "--resume" => match it.next() {
                Some(id) if !id.starts_with('-') => out.extend(["--session".to_string(), id.clone()]),
                _ => return Err(none.into()),
            },
            _ => match a.strip_prefix("--resume=") {
                Some("") => return Err(none.into()),
                Some(id) => out.extend(["--session".to_string(), id.to_string()]),
                None => out.push(a.clone()),
            },
        }
    }
    Ok(out)
}

/// `askcat code …`
pub fn run(c: &Config, args: &[String]) -> i32 {
    let (mut with, mut print_only, mut own_model, mut rest, mut skill, mut sync) = (None, false, false, vec![], true, c.sync);
    let (mut web, mut port) = (false, WEB_PORT);
    let mut model_arg: Option<(String, String)> = None; // (--model or -m, as given, and the model)
    let mut it = args.iter();
    while let Some(a) = it.next() {
        match a.as_str() {
            "--with" | "--default" => {
                let Some(h) = it.next().and_then(|x| Harness::parse(x)) else {
                    eprintln!("askcat: {a} opencode, claude or codex\n{}", usage(c));
                    return 2;
                };
                if a == "--default" {
                    let mut f = crate::config::load_file();
                    f.harness = h.id().to_string();
                    if let Err(e) = crate::config::save(&f) {
                        eprintln!("askcat: {e}");
                        return 1;
                    }
                    println!("`askcat code` starts {} from now on.", h.title());
                    return 0;
                }
                with = Some(h);
            }
            "--print-setup" => print_only = true,
            "--web" => web = true,
            "--port" => match it.next().and_then(|p| p.parse::<u16>().ok()).filter(|p| *p > 0) {
                Some(p) => port = p,
                None => {
                    eprintln!("askcat: --port a port number (1–65535)");
                    return 2;
                }
            },
            "--own-model" => own_model = true,
            "--no-skill" => skill = false,
            "--no-sync" => sync = false,
            "--sync" => {
                let on = match it.next().map(String::as_str) {
                    Some("on") => true,
                    Some("off") => false,
                    _ => {
                        eprintln!("askcat: --sync on or off (now: {})", if c.sync { "on" } else { "off" });
                        return 2;
                    }
                };
                let mut f = crate::config::load_file();
                f.sync = on;
                if let Err(e) = crate::config::save(&f) {
                    eprintln!("askcat: {e}");
                    return 1;
                }
                println!("{}", if on { "OpenCode's sessions are sent to askcat web after each run in the terminal." } else { "OpenCode's sessions aren't sent to askcat web any more (what was sent stays there till you delete it)." });
                return 0;
            }
            "--model" | "-m" => {
                let Some(m) = it.next() else {
                    eprintln!("askcat: {a} which model (`askcat models` lists them)");
                    return 2;
                };
                model_arg = Some((a.clone(), m.clone()));
            }
            "--help" if rest.is_empty() => {
                println!("{}", usage(c));
                return 0;
            }
            _ => rest.push(a.clone()),
        }
    }
    let h = with.unwrap_or_else(|| Harness::parse(c.harness_or_default()).unwrap_or(Harness::OpenCode));
    if web && h != Harness::OpenCode {
        eprintln!("askcat: --web is OpenCode's (its web screen): askcat code --with opencode --web [--port {WEB_PORT}] [DIR]");
        return 2;
    }
    if web && rest.iter().any(|a| ["-c", "--continue", "-r", "--resume", "-s", "--session"].contains(&a.as_str()) || a.starts_with("--resume=") || a.starts_with("--session=")) {
        eprintln!("askcat: --web starts OpenCode's web screen, where you pick a session; -c, -r and --session are for the terminal");
        return 2;
    }
    if h == Harness::OpenCode && !web {
        match opencode_resume(&rest) {
            Ok(r) => rest = r,
            Err(why) => {
                eprintln!("askcat: {why}");
                return 2;
            }
        }
    }
    if !web && port != WEB_PORT {
        eprintln!("askcat: --port goes with --web");
        return 2;
    }
    // (--model names an askcat model for OpenCode and Codex (not with --own-model); Claude Code's, and Codex's own, are theirs: passed on)
    let named = match model_arg {
        Some((flag, m)) if h == Harness::Claude || (h == Harness::Codex && own_model) => {
            rest.splice(0..0, [flag, m]);
            None
        }
        Some((_, m)) => Some(m),
        None => None,
    };
    let c = &Config { model: named.clone().unwrap_or_else(|| c.model.clone()), ..c.clone() };
    let mcp = mcp_command();
    let mut cmd_args: Vec<String> = vec![];
    let mut env: Vec<(&str, String)> = vec![("ASKCAT_TOKEN", c.token.clone()), ("ASKCAT_SERVER", c.server.clone())];
    let setup: Value = match h {
        Harness::OpenCode => {
            let models = match Api::new(&c.server, &c.token).models() {
                Ok(m) => m,
                Err(e) => {
                    eprintln!("askcat: {e}");
                    return 1;
                }
            };
            if let Some(m) = named.as_deref().filter(|m| !models.iter().any(|x| x["id"] == *m)) {
                eprintln!("askcat: {m}: not among your models (`askcat models`)");
                return 1;
            }
            let conf = opencode_setup(c, &models, mcp.as_deref());
            if web {
                env.push(("OPENCODE_CONFIG_CONTENT", conf.to_string()));
                return run_web(c, &conf, env, &rest, port, skill, mcp.is_some(), print_only);
            }
            if !rest.iter().any(|a| a == "--standalone" || a.starts_with("--server")) {
                cmd_args.push("--standalone".into()); // (OpenCode's own server for this run, reading this setup; any of its commands takes it)
            }
            env.push(("OPENCODE_CONFIG_CONTENT", conf.to_string()));
            conf
        }
        Harness::Claude => match &mcp {
            Some(m) => {
                let conf = claude_setup(c, m);
                // (one argument, `=`: Claude Code's --mcp-config takes several values, and would take the next argument, a prompt, as one)
                cmd_args.push(format!("--mcp-config={conf}"));
                conf
            }
            None => Value::Null,
        },
        Harness::Codex => {
            let (model, window) = if own_model {
                (None, None)
            } else {
                let models = match Api::new(&c.server, &c.token).models() {
                    Ok(m) => m,
                    Err(e) => {
                        eprintln!("askcat: {e}");
                        return 1;
                    }
                };
                if let Some(m) = named.as_deref().filter(|m| !models.iter().any(|x| x["id"] == *m)) {
                    eprintln!("askcat: {m}: not among your models (`askcat models`)");
                    return 1;
                }
                match pick_model(c, &models) {
                    Some(m) => {
                        let w = window_of(&models, &m);
                        (Some(m), w)
                    }
                    None => {
                        eprintln!("askcat: no askcat model to run Codex on (`askcat models`); --own-model runs it on its own");
                        return 1;
                    }
                }
            };
            let over = codex_setup(c, mcp.as_deref(), model.as_deref(), window);
            for o in &over {
                cmd_args.extend(["-c".to_string(), o.clone()]);
            }
            json!(over)
        }
    };
    let here = std::env::current_dir().unwrap_or_else(|_| PathBuf::from("."));
    if print_only {
        let skill_at = skill.then(|| here.join(h.skills_dir()).join("csw-studio").join("SKILL.md").display().to_string());
        println!("{}", serde_json::to_string_pretty(&json!({"with": h.id(), "setup": setup, "skill": skill_at})).unwrap());
        return 0;
    }
    let Some(exe) = h.find() else {
        let (_, var) = h.exe();
        eprintln!("{} isn't installed (or not on PATH). Install it with its official installer, then run `askcat code` again:\n{}\nOr point {var} at its executable.", h.title(), h.install());
        return 127;
    };
    if mcp.is_none() {
        eprintln!("askcat: askcat-mcp wasn't found, so {} starts without askcat's tools. Install it (`uv tool install askcat-mcp`, or from askcat's release files), or set ASKCAT_MCP.", h.title());
    }
    // (put even without askcat-mcp: the skill says how to install it, and what it teaches holds once it's there (the user, 2026-12-23))
    let placed = if skill {
        match place_skill(&here, h) {
            Ok(p) => Some(p),
            Err(why) => {
                eprintln!("askcat: the CSW Studio skill wasn't put for this run ({why}).");
                None
            }
        }
    } else {
        None
    };
    let mut cmd = Command::new(&exe);
    cmd.args(&cmd_args).args(&rest);
    for (k, v) in env {
        cmd.env(k, v);
    }
    RUNNING.store(true, Ordering::SeqCst);
    let (code, started) = match cmd.status() {
        Ok(s) => (s.code().unwrap_or(1), true),
        Err(e) => {
            eprintln!("askcat: {} could not be started: {e}", h.title());
            (1, false)
        }
    };
    RUNNING.store(false, Ordering::SeqCst);
    if let Some(p) = placed {
        p.take_away();
    }
    // (OpenCode's sessions to askcat web's list, after a run that may have made some; its exit code kept whatever happens)
    if started && sync && h == Harness::OpenCode {
        if let Some(dir) = crate::sync::run_makes_sessions(&rest, &here) {
            let how: Vec<String> = match rest.iter().position(|a| a == "--server") {
                Some(i) if i + 1 < rest.len() => vec!["--server".into(), rest[i + 1].clone()],
                _ => match rest.iter().find(|a| a.starts_with("--server=")) {
                    Some(a) => vec![a.clone()],
                    None => vec!["--standalone".into()],
                },
            };
            EXIT.store(code, Ordering::SeqCst);
            SYNCING.store(true, Ordering::SeqCst);
            crate::sync::after_run(c, &exe, &dir, &how);
            SYNCING.store(false, Ordering::SeqCst);
        }
    }
    code
}

/// The port `askcat code --web` takes unless told: the one the Tailscale serve entry for OpenCode's web screen points at
pub const WEB_PORT: u16 = 8096;

/// A password made for one run: 32 letters and digits (OpenCode's server takes it by Basic auth, the user "opencode")
pub fn password() -> String {
    const A: &[u8] = b"ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789";
    let mut out = String::new();
    while out.len() < 32 {
        let mut b = [0u8; 64];
        getrandom::getrandom(&mut b).expect("no randomness from the system");
        // (only bytes below a whole multiple of the letters: each letter as likely as the next)
        let top = (256 / A.len() * A.len()) as u8;
        out.extend(b.iter().filter(|x| **x < top).map(|x| A[*x as usize % A.len()] as char).take(32 - out.len()));
    }
    out
}

/// The address Tailscale serves `port` at, from `tailscale serve status --json` (a Web entry whose handler proxies to
/// 127.0.0.1:<port> or localhost:<port>): https://host[:port]
pub fn served_from(status: &Value, port: u16) -> Option<String> {
    let mut found: Vec<String> = vec![];
    for (at, entry) in status["Web"].as_object()? {
        for (_, h) in entry["Handlers"].as_object().into_iter().flatten() {
            let to = h["Proxy"].as_str().unwrap_or("").trim_end_matches('/');
            let to = to.strip_prefix("http://").unwrap_or(to);
            if [format!("127.0.0.1:{port}"), format!("localhost:{port}"), port.to_string()].iter().any(|x| x == to) {
                found.push(match at.strip_suffix(":443") {
                    Some(host) => format!("https://{host}"),
                    None => format!("https://{at}"),
                });
            }
        }
    }
    found.sort();
    found.into_iter().next()
}

/// Where the web screen is opened: through Tailscale serve, if an entry of it points at the port; else on this computer only
fn web_address(port: u16) -> (String, bool) {
    let exe = match std::env::var("ASKCAT_TAILSCALE") {
        Ok(p) if !p.is_empty() => Some(PathBuf::from(p)),
        _ => which("tailscale"),
    };
    let status = exe.and_then(|e| Command::new(e).args(["serve", "status", "--json"]).stdin(std::process::Stdio::null()).stderr(std::process::Stdio::null()).output().ok())
        .filter(|o| o.status.success())
        .and_then(|o| serde_json::from_slice::<Value>(&o.stdout).ok());
    match status.as_ref().and_then(|s| served_from(s, port)) {
        Some(a) => (a, true),
        None => (format!("http://127.0.0.1:{port}"), false),
    }
}

/// `askcat code --with opencode --web`: `opencode serve` on 127.0.0.1:<port> in DIR, with askcat's setup (OPENCODE_CONFIG_CONTENT), the
/// CSW Studio skill put in DIR, and a password made for the run (OPENCODE_PASSWORD / OPENCODE_SERVER_PASSWORD), printed once.
/// Ctrl-C ends it (it's OpenCode's), and askcat takes the skill away. Never on 0.0.0.0: --hostname is refused.
#[allow(clippy::too_many_arguments)]
fn run_web(c: &Config, conf: &Value, mut env: Vec<(&str, String)>, rest: &[String], port: u16, skill: bool, mcp: bool, print_only: bool) -> i32 {
    let mut dir: Option<PathBuf> = None;
    let mut theirs: Vec<String> = vec![];
    for a in rest {
        if a.starts_with("--hostname") || a.starts_with("--port") || a == "--service" || a == "--stdio" {
            eprintln!("askcat: {a}: askcat code --web serves on 127.0.0.1 only, at --port (askcat's own)");
            return 2;
        }
        if a.starts_with('-') {
            theirs.push(a.clone());
        } else if dir.is_none() {
            dir = Some(PathBuf::from(a));
        } else {
            eprintln!("askcat: {a}: one folder (askcat code --with opencode --web [--port {WEB_PORT}] [DIR])");
            return 2;
        }
    }
    let here = std::env::current_dir().unwrap_or_else(|_| PathBuf::from("."));
    let dir = match dir.map(|d| if d.is_absolute() { d } else { here.join(d) }) {
        Some(d) if !d.is_dir() => {
            eprintln!("askcat: {}: no such folder", d.display());
            return 2;
        }
        Some(d) => d.canonicalize().unwrap_or(d),
        None => here,
    };
    if print_only {
        let skill_at = skill.then(|| dir.join(Harness::OpenCode.skills_dir()).join("csw-studio").join("SKILL.md").display().to_string());
        println!("{}", serde_json::to_string_pretty(&json!({"with": "opencode", "web": {"host": "127.0.0.1", "port": port, "dir": dir}, "setup": conf, "skill": skill_at})).unwrap());
        return 0;
    }
    // (taken already, by another run or anything else: refused, never another port by itself, as the serve entry points at this one)
    match std::net::TcpListener::bind(("127.0.0.1", port)) {
        Ok(l) => drop(l),
        Err(e) => {
            eprintln!("askcat: port {port} is taken ({e}): end what has it, or give another with --port");
            return 1;
        }
    }
    let Some(exe) = Harness::OpenCode.find() else {
        eprintln!("OpenCode isn't installed (or not on PATH). Install it with its official installer, then run `askcat code --web` again:\n{}\nOr point ASKCAT_OPENCODE at its executable.", Harness::OpenCode.install());
        return 127;
    };
    if !mcp {
        eprintln!("askcat: askcat-mcp wasn't found, so OpenCode starts without askcat's tools. Install it (`uv tool install askcat-mcp`, or from askcat's release files), or set ASKCAT_MCP.");
    }
    let placed = if skill {
        match place_skill(&dir, Harness::OpenCode) {
            Ok(p) => Some(p),
            Err(why) => {
                eprintln!("askcat: the CSW Studio skill wasn't put for this run ({why}).");
                None
            }
        }
    } else {
        None
    };
    let pw = password();
    env.push(("OPENCODE_PASSWORD", pw.clone()));
    env.push(("OPENCODE_SERVER_PASSWORD", pw.clone()));
    let (address, served) = web_address(port);
    let mut args: Vec<String> = vec!["serve".into(), "--hostname".into(), "127.0.0.1".into(), "--port".into(), port.to_string()];
    if served {
        args.extend(["--cors".into(), address.clone()]);
    }
    args.extend(theirs);
    println!("OpenCode's web screen, on your askcat models ({}), in {}:\n", c.server, dir.display());
    println!("  open      {address}{}", if served { format!("   (Tailscale serve points it at port {port})") } else { "   (this computer only)".into() });
    println!("  username  opencode");
    println!("  password  {pw}   (made for this run; shown only here)\n");
    println!("The same run in OpenCode's own screen, from another terminal here:");
    println!("  OPENCODE_PASSWORD='<the password>' opencode --server http://127.0.0.1:{port} {}", dir.display());
    println!("Ctrl-C ends it.");
    let _ = std::io::Write::flush(&mut std::io::stdout());
    let mut cmd = Command::new(exe);
    cmd.args(&args).current_dir(&dir);
    for (k, v) in env {
        cmd.env(k, v);
    }
    RUNNING.store(true, Ordering::SeqCst);
    let code = match cmd.status() {
        Ok(s) => s.code().unwrap_or(130),
        Err(e) => {
            eprintln!("askcat: OpenCode could not be started: {e}");
            1
        }
    };
    RUNNING.store(false, Ordering::SeqCst);
    if let Some(p) = placed {
        p.take_away();
    }
    code
}

#[cfg(test)]
mod tests {
    use super::*;
    fn conf() -> Config {
        Config { server: "https://box.example".into(), token: "t0ken".into(), model: "ollama/b".into(), harness: String::new(), sync: true }
    }
    #[test]
    fn opencode_has_provider_model_and_mcp() {
        let c = conf();
        let ms = vec![json!({"id": "ollama/a", "name": "a"}), json!({"id": "ollama/b", "name": "b"})];
        let s = opencode_setup(&c, &ms, Some(&["askcat-mcp".to_string()]));
        assert_eq!(s["model"], "askcat/ollama/b");
        assert_eq!(s["providers"]["askcat"]["settings"]["baseURL"], "https://box.example/api/askcat/v1");
        assert_eq!(s["providers"]["askcat"]["settings"]["apiKey"], "{env:ASKCAT_TOKEN}");
        assert_eq!(s["mcp"]["servers"]["askcat"]["command"][0], "askcat-mcp");
        assert!(!s.to_string().contains("t0ken"), "the token is never in the setup");
        let none = opencode_setup(&Config { model: String::new(), ..c }, &ms, None);
        assert_eq!(none["model"], "askcat/ollama/a");
        assert!(none.get("mcp").is_none());
    }
    #[test]
    fn claude_and_codex_get_mcp_not_the_token() {
        let c = conf();
        let m = vec!["/x/uvx".to_string(), "--from".into(), "a b\"c".into(), "askcat-mcp".into()];
        let s = claude_setup(&c, &m);
        assert_eq!(s["mcpServers"]["askcat"]["command"], "/x/uvx");
        assert_eq!(s["mcpServers"]["askcat"]["args"][1], "a b\"c");
        assert_eq!(s["mcpServers"]["askcat"]["env"]["ASKCAT_TOKEN"], "${ASKCAT_TOKEN}");
        let o = codex_setup(&c, Some(&m), None, None);
        assert_eq!(o[0], "mcp_servers.askcat.command=\"/x/uvx\"");
        assert_eq!(o[1], "mcp_servers.askcat.args=[\"--from\",\"a b\\\"c\",\"askcat-mcp\"]");
        let p = codex_setup(&c, None, Some("ollama/b"), None);
        assert!(p.contains(&"model_provider=\"askcat\"".to_string()) && p.contains(&"model_providers.askcat.wire_api=\"responses\"".to_string()));
        assert!(p.contains(&"model_providers.askcat.base_url=\"https://box.example/api/askcat/v1\"".to_string()) && p.contains(&"model=\"ollama/b\"".to_string()));
        assert!(!p.join(" ").contains("t0ken"));
        assert!(!o.join(" ").contains("t0ken") && !s.to_string().contains("t0ken"));
        assert!(!p.iter().any(|x| x.starts_with("model_context_window") || x.starts_with("model_auto_compact")), "no window: none said");
        let w = codex_setup(&c, None, Some("ollama/b"), Some(32768));
        assert!(w.contains(&"model_context_window=32768".to_string()) && w.contains(&"model_auto_compact_token_limit=24576".to_string()), "{w:?}");
        let small = codex_setup(&c, None, Some("ollama/b"), Some(8192));
        assert!(small.contains(&"model_auto_compact_token_limit=6144".to_string()), "{small:?}");
        assert!(!codex_setup(&c, Some(&m), None, Some(32768)).iter().any(|x| x.starts_with("model")), "--own-model: Codex's own");
    }
    #[test]
    fn the_model_picked_as_askcat_web_picks_it() {
        let ms = vec![json!({"id": "ollama/a:1b"}), json!({"id": "pictures/local", "image": true, "default": true}), json!({"id": "ollama/gemma4:e4b", "default": true}), json!({"id": "x/y"})];
        let none = Config { model: String::new(), ..conf() };
        assert_eq!(pick_model(&none, &ms).as_deref(), Some("ollama/gemma4:e4b"), "the server's default");
        assert_eq!(pick_model(&Config { model: "x/y".into(), ..conf() }, &ms).as_deref(), Some("x/y"), "the remembered one first");
        assert_eq!(pick_model(&Config { model: "gone/z".into(), ..conf() }, &ms).as_deref(), Some("ollama/gemma4:e4b"), "the remembered one gone: the server's");
        let plain = vec![json!({"id": "pictures/local", "image": true}), json!({"id": "ollama/b"}), json!({"id": "ollama/a"})];
        assert_eq!(pick_model(&none, &plain).as_deref(), Some("ollama/b"), "no default said: the first that isn't a picture model");
        assert_eq!(window_of(&[json!({"id": "ollama/b", "context_window": 32768})], "ollama/b"), Some(32768));
        assert_eq!(window_of(&[json!({"id": "x/y"})], "x/y"), None);
    }
    #[test]
    fn the_skill_is_put_beside_nothing_of_theirs_and_taken_away() {
        let dir = std::env::temp_dir().join(format!("askcat-skill-{}-{}", std::process::id(), line!()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        for h in Harness::ALL {
            let p = place_skill(&dir, h).unwrap();
            assert_eq!(p.file, dir.join(h.skills_dir()).join("csw-studio/SKILL.md"));
            assert_eq!(std::fs::read_to_string(&p.file).unwrap(), SKILL);
            assert!(place_skill(&dir, h).is_err(), "never twice, never over what's there");
            p.take_away();
            assert!(!dir.join(h.skills_dir().split('/').next().unwrap()).exists(), "the folders made for it went too");
        }
        // (the person's own folder of skills stays, with what's in it; their own csw-studio isn't touched)
        let theirs = dir.join(".claude/skills/mine");
        std::fs::create_dir_all(&theirs).unwrap();
        let p = place_skill(&dir, Harness::Claude).unwrap();
        p.take_away();
        assert!(theirs.is_dir() && !dir.join(".claude/skills/csw-studio").exists());
        std::fs::create_dir_all(dir.join(".agents/skills/csw-studio")).unwrap();
        std::fs::write(dir.join(".agents/skills/csw-studio/SKILL.md"), "mine").unwrap();
        assert!(place_skill(&dir, Harness::Codex).is_err());
        assert_eq!(std::fs::read_to_string(dir.join(".agents/skills/csw-studio/SKILL.md")).unwrap(), "mine");
        // (changed during the run: the person's now, it stays)
        let p = place_skill(&dir, Harness::OpenCode).unwrap();
        std::fs::write(&p.file, "changed").unwrap();
        p.take_away();
        assert_eq!(std::fs::read_to_string(dir.join(".opencode/skills/csw-studio/SKILL.md")).unwrap(), "changed");
        assert!(SKILL.starts_with("---\nname: csw-studio\n"));
        let _ = std::fs::remove_dir_all(&dir);
    }
    #[test]
    fn the_web_screen_address_and_password() {
        let status = json!({"TCP": {"10016": {"HTTPS": true}}, "Web": {
            "box.example.ts.net:10000": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8070"}}},
            "box.example.ts.net:10016": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8096"}}},
            "box.example.ts.net:443": {"Handlers": {"/": {"Proxy": "http://localhost:9123/"}}}}});
        assert_eq!(served_from(&status, 8096).as_deref(), Some("https://box.example.ts.net:10016"));
        assert_eq!(served_from(&status, 9123).as_deref(), Some("https://box.example.ts.net"));
        assert_eq!(served_from(&status, 8097), None);
        assert_eq!(served_from(&json!({}), 8096), None);
        let (a, b) = (password(), password());
        assert!(a.len() == 32 && a != b && a.chars().all(|c| c.is_ascii_alphanumeric()));
    }
    #[test]
    fn resume_is_opencodes_session() {
        let v = |x: &[&str]| x.iter().map(|s| s.to_string()).collect::<Vec<_>>();
        assert_eq!(opencode_resume(&v(&["-r", "ses_1"])).unwrap(), v(&["--session", "ses_1"]));
        assert_eq!(opencode_resume(&v(&["--resume=ses_2", "proj"])).unwrap(), v(&["--session", "ses_2", "proj"]));
        assert_eq!(opencode_resume(&v(&["-c", "run", "hi"])).unwrap(), v(&["-c", "run", "hi"]), "-c is OpenCode's own");
        for bad in [&["-r"][..], &["-r", "--auto"], &["--resume="]] {
            assert!(opencode_resume(&v(bad)).unwrap_err().contains("askcat session list"), "{bad:?}");
        }
    }
    #[test]
    fn harness_names() {
        assert_eq!(Harness::parse("Claude"), Some(Harness::Claude));
        assert_eq!(Harness::parse("vim"), None);
        assert!(Harness::ALL.iter().all(|h| Harness::parse(h.id()) == Some(*h)));
    }
}
