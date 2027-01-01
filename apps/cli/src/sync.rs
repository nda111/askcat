//! OpenCode's sessions, sent to the askcat server after each OpenCode run in the terminal (task 51, way b), so askcat web lists them
//! ("In the terminal"), read only. Only what changed since the last send; nothing if the sync is off (`--no-sync`, or `"sync": false` in
//! the config: `askcat code --sync off`), and never a failure of OpenCode's run: what goes wrong is one short line on stderr.
//!
//! OpenCode 2.6.7's own commands, in the folder of the run: `opencode --standalone session list --format json -n 100` (the project's
//! top-level sessions, newest first: id, title, created, updated (ms), directory) and `opencode --standalone session export ID` (its info and
//! messages). What is sent of each: its id, title, times, the last name of its folder (never the path), and its turns as text: the
//! person's words, the answers' words, each tool call as one short line (its name only: no input, no output, no file). Capped
//! (`MAX_TURNS`, `MAX_BYTES`, `MAX_TURN_BYTES`), with what was cut said.

use crate::api::Api;
use crate::config::Config;
use serde_json::{json, Map, Value};
use std::collections::HashMap;
use std::io::Read;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

pub const MAX_TURNS: usize = 200;
pub const MAX_BYTES: usize = 200 * 1024;
pub const MAX_TURN_BYTES: usize = 50 * 1024;
/// Sessions sent in one go (the newest changed first; the rest the next time)
pub const MAX_SENT: usize = 20;
const LISTED: &str = "100";
const KEPT: usize = 5000;
const CUT_MARK: &str = "\n\n[… the rest of this turn wasn't sent]";

/// The root flags of OpenCode that take a value (to find its subcommand or folder after them)
const VALUED: [&str; 8] = ["-s", "--session", "-p", "--prompt", "--server", "--log-level", "--completions", "-m"];

/// Whether this run of OpenCode may make sessions, and in which folder: plain (its screen), `run`, `mini`, or a folder given; not its
/// other subcommands (`session`, `models`, `auth`, …), which make none
pub fn run_makes_sessions(rest: &[String], here: &Path) -> Option<PathBuf> {
    let mut it = rest.iter();
    while let Some(a) = it.next() {
        if VALUED.contains(&a.as_str()) {
            it.next();
            continue;
        }
        if a.starts_with('-') {
            continue;
        }
        return match a.as_str() {
            "run" | "mini" => Some(here.to_path_buf()),
            _ => {
                let p = here.join(a);
                p.is_dir().then_some(p)
            }
        };
    }
    Some(here.to_path_buf())
}

/// The last name of a folder, whichever the separators (no path ever leaves the computer)
pub fn folder_name(dir: &str) -> String {
    let last = dir.split(['/', '\\']).rfind(|x| !x.is_empty()).unwrap_or("");
    let last: String = last.chars().filter(|c| !c.is_control()).take(120).collect();
    last
}

fn cut_to(s: &str, bytes: usize) -> &str {
    if s.len() <= bytes {
        return s;
    }
    let mut at = bytes;
    while !s.is_char_boundary(at) {
        at -= 1;
    }
    &s[..at]
}

fn tool_line(p: &Value) -> String {
    let name: String = p["name"].as_str().unwrap_or("tool").chars().filter(|c| c.is_ascii_alphanumeric() || "_.:-".contains(*c)).take(80).collect();
    let failed = p.pointer("/state/status").and_then(Value::as_str) == Some("error");
    format!("[tool: {}{}]", if name.is_empty() { "tool" } else { &name }, if failed { ", failed" } else { "" })
}

/// One session as it's sent: from its line of `session list` and its `session export`
pub fn session_of(listed: &Value, export: &Value) -> Option<Value> {
    let id = listed["id"].as_str()?;
    if id.is_empty() || id.len() > 100 || !id.chars().all(|c| c.is_ascii_alphanumeric() || c == '_' || c == '-') {
        return None;
    }
    let info = &export["info"];
    let title: String = info["title"].as_str().or(listed["title"].as_str()).unwrap_or("").chars().filter(|c| !c.is_control()).take(300).collect();
    let dir = listed["directory"].as_str().or(info.pointer("/location/directory").and_then(Value::as_str)).unwrap_or("");
    let ms = |v: &Value| v.as_f64().map(|x| x / 1000.0);
    let created = ms(&listed["created"]).or(ms(&info["time"]["created"])).unwrap_or(0.0);
    let updated = ms(&listed["updated"]).or(ms(&info["time"]["updated"])).unwrap_or(created);
    // (each message: the person's, or the answer's; one answer's several messages (a tool, then words) are one turn)
    let mut turns: Vec<(String, String, f64)> = vec![];
    for m in export["messages"].as_array().map(Vec::as_slice).unwrap_or(&[]) {
        let at = ms(&m["time"]["created"]).unwrap_or(updated);
        let (role, text) = match m["type"].as_str() {
            Some("user") => {
                let t = m["text"].as_str().map(String::from).unwrap_or_else(|| {
                    m["content"].as_array().map(|c| c.iter().filter(|p| p["type"] == "text").filter_map(|p| p["text"].as_str()).collect::<Vec<_>>().join("\n\n")).unwrap_or_default()
                });
                ("person", t)
            }
            Some("assistant") => {
                let mut parts = vec![];
                for p in m["content"].as_array().map(Vec::as_slice).unwrap_or(&[]) {
                    match p["type"].as_str() {
                        Some("text") => parts.extend(p["text"].as_str().filter(|t| !t.trim().is_empty()).map(String::from)),
                        Some("tool") => parts.push(tool_line(p)),
                        _ => {} // (its thinking, files, steps: not sent)
                    }
                }
                ("answer", parts.join("\n\n"))
            }
            _ => continue,
        };
        if text.trim().is_empty() {
            continue;
        }
        match turns.last_mut() {
            Some(last) if last.0 == role && role == "answer" => {
                last.1.push_str("\n\n");
                last.1.push_str(&text);
            }
            _ => turns.push((role.to_string(), text, at)),
        }
    }
    let mut out: Vec<Value> = vec![];
    for (role, text, at) in turns {
        let t = if text.len() > MAX_TURN_BYTES { format!("{}{CUT_MARK}", cut_to(&text, MAX_TURN_BYTES)) } else { text };
        out.push(json!({"role": role, "text": t, "at": at}));
    }
    let mut cut = out.len().saturating_sub(MAX_TURNS);
    out.drain(..cut);
    let mut size: usize = out.iter().map(|t| t["text"].as_str().map_or(0, str::len)).sum();
    while size > MAX_BYTES && !out.is_empty() {
        size -= out[0]["text"].as_str().map_or(0, str::len);
        out.remove(0);
        cut += 1;
    }
    Some(json!({"id": id, "title": title, "folder": folder_name(dir), "created": created, "updated": updated, "turns": out, "cut": cut}))
}

/// What was sent, per server: {server: {id: updated}} (beside the config; nothing of the sessions' own)
fn sent_path() -> PathBuf {
    crate::config::path().with_file_name("sent-sessions.json")
}

fn load_sent() -> Map<String, Value> {
    std::fs::read_to_string(sent_path()).ok().and_then(|t| serde_json::from_str::<Value>(&t).ok()).and_then(|v| v.as_object().cloned()).unwrap_or_default()
}

fn save_sent(all: &Map<String, Value>) {
    let p = sent_path();
    if let Some(d) = p.parent() {
        let _ = std::fs::create_dir_all(d);
    }
    let tmp = p.with_extension("json.part");
    if std::fs::write(&tmp, serde_json::to_string(all).unwrap_or_default()).is_ok() {
        let _ = std::fs::rename(&tmp, &p);
    }
}

/// OpenCode's output of one command, or why not (within `most`; its stderr not shown)
fn opencode(exe: &Path, how: &[String], args: &[&str], dir: &Path, most: Duration) -> Result<String, String> {
    let mut child = Command::new(exe).args(how).args(args).current_dir(dir).stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::null())
        .env_remove("OPENCODE_CONFIG_CONTENT").spawn().map_err(|e| e.to_string())?;
    let mut out = child.stdout.take().ok_or("no output")?;
    let reader = std::thread::spawn(move || {
        let mut s = String::new();
        let _ = out.read_to_string(&mut s);
        s
    });
    let until = Instant::now() + most;
    loop {
        match child.try_wait() {
            Ok(Some(st)) => {
                let s = reader.join().unwrap_or_default();
                return if st.success() { Ok(s) } else { Err(format!("OpenCode's `{}` ended with {}", args.join(" "), st.code().unwrap_or(1))) };
            }
            Ok(None) if Instant::now() < until => std::thread::sleep(Duration::from_millis(20)),
            _ => {
                let _ = child.kill();
                let _ = child.wait();
                return Err(format!("OpenCode's `{}` took too long", args.join(" ")));
            }
        }
    }
}

/// After an OpenCode run in the terminal: its changed sessions sent. `how`: OpenCode's own server flag as the run had it.
pub fn after_run(c: &Config, exe: &Path, dir: &Path, how: &[String]) {
    let say = |why: &str| eprintln!("askcat: OpenCode's sessions weren't sent to askcat web ({why}; `--no-sync` or `askcat code --sync off` stops this).");
    if c.server.is_empty() || c.token.is_empty() {
        return say("not signed in: `askcat login`");
    }
    let listed = match opencode(exe, how, &["session", "list", "--format", "json", "-n", LISTED], dir, Duration::from_secs(30)) {
        Ok(t) => match serde_json::from_str::<Value>(t.trim()) {
            Ok(Value::Array(a)) => a,
            _ => return say("OpenCode's list of sessions could not be read"),
        },
        Err(e) => return say(&e),
    };
    let mut all = load_sent();
    let mine = all.get(&c.server).and_then(Value::as_object).cloned().unwrap_or_default();
    let mut changed: Vec<&Value> = listed.iter().filter(|s| s["id"].as_str().is_some_and(|id| mine.get(id) != Some(&s["updated"]))).collect();
    changed.sort_by(|a, b| b["updated"].as_f64().unwrap_or(0.0).total_cmp(&a["updated"].as_f64().unwrap_or(0.0)));
    if changed.is_empty() {
        return;
    }
    let more = changed.len().saturating_sub(MAX_SENT);
    changed.truncate(MAX_SENT);
    let api = Api::quick(&c.server, &c.token);
    let mut now: HashMap<String, Value> = HashMap::new();
    let mut problem = None;
    for s in changed {
        let id = s["id"].as_str().unwrap_or("");
        let Ok(text) = opencode(exe, how, &["session", "export", id], dir, Duration::from_secs(30)) else { continue };
        let Some(body) = serde_json::from_str::<Value>(text.trim()).ok().and_then(|e| session_of(s, &e)) else { continue };
        match api.put(&format!("/api/askcat/terminal/{id}"), &body) {
            Ok(_) => {
                now.insert(id.to_string(), s["updated"].clone());
            }
            Err(e) if e.contains("could not be reached") || e.contains("token") || e.contains(" 403") || e.contains(" 404") => {
                problem = Some(e);
                break;
            }
            Err(e) => problem = Some(e),
        }
    }
    if !now.is_empty() {
        let mut mine = mine;
        mine.extend(now);
        if mine.len() > KEPT {
            let mut by: Vec<(String, f64)> = mine.iter().map(|(k, v)| (k.clone(), v.as_f64().unwrap_or(0.0))).collect();
            by.sort_by(|a, b| a.1.total_cmp(&b.1));
            for (k, _) in by.iter().take(mine.len() - KEPT) {
                mine.remove(k);
            }
        }
        all.insert(c.server.clone(), Value::Object(mine));
        save_sent(&all);
    }
    if let Some(e) = problem {
        say(&e);
    } else if more > 0 {
        eprintln!("askcat: {MAX_SENT} OpenCode sessions sent to askcat web; {more} more the next time.");
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn export() -> Value {
        json!({"info": {"id": "ses_1", "title": "Fix the build", "time": {"created": 1000, "updated": 5000}, "location": {"directory": "/home/someone/code/myproj"}},
            "messages": [
                {"id": "m1", "type": "user", "time": {"created": 1000}, "text": "Why does it fail?", "files": [{"path": "/home/someone/code/myproj/secret.txt", "content": "S3CRET"}]},
                {"id": "m2", "type": "assistant", "time": {"created": 2000}, "content": [
                    {"type": "reasoning", "text": "thinking hard"},
                    {"type": "tool", "id": "c1", "name": "read", "state": {"status": "completed", "input": {"path": "/home/someone/code/myproj/main.rs"}, "output": "fn main() { FILE BODY }"}},
                    {"type": "tool", "id": "c2", "name": "bash", "state": {"status": "error", "input": {"command": "cargo build"}, "error": {"message": "OUTPUT BODY"}}}]},
                {"id": "m3", "type": "assistant", "time": {"created": 3000}, "content": [{"type": "text", "text": "It's **the lock file**."}]},
                {"id": "m4", "type": "idle", "time": {"created": 3100}},
                {"id": "m5", "type": "user", "time": {"created": 4000}, "text": "Thanks"}]})
    }

    #[test]
    fn what_is_sent_of_a_session() {
        let listed = json!({"id": "ses_1", "title": "Fix the build", "created": 1000, "updated": 5000, "directory": "/home/someone/code/myproj", "projectId": "abc"});
        let s = session_of(&listed, &export()).unwrap();
        assert_eq!(s["folder"], "myproj");
        assert_eq!(s["created"], 1.0);
        assert_eq!(s["updated"], 5.0);
        assert_eq!(s["cut"], 0);
        let turns = s["turns"].as_array().unwrap();
        assert_eq!(turns.len(), 3, "{turns:?}");
        assert_eq!(turns[0], json!({"role": "person", "text": "Why does it fail?", "at": 1.0}));
        assert_eq!(turns[1]["role"], "answer");
        assert_eq!(turns[1]["text"], "[tool: read]\n\n[tool: bash, failed]\n\nIt's **the lock file**.");
        assert_eq!(turns[2]["text"], "Thanks");
        let all = s.to_string();
        for never in ["/home/someone", "S3CRET", "FILE BODY", "OUTPUT BODY", "cargo build", "thinking hard", "projectId", "main.rs"] {
            assert!(!all.contains(never), "{never} was sent");
        }
        let keys: Vec<&String> = s.as_object().unwrap().keys().collect();
        assert_eq!(keys, ["created", "cut", "folder", "id", "title", "turns", "updated"]);
    }

    #[test]
    fn caps_and_what_was_cut() {
        let mut msgs = vec![];
        for i in 0..250 {
            msgs.push(json!({"type": if i % 2 == 0 { "user" } else { "assistant" }, "time": {"created": i}, "text": format!("q{i}"), "content": [{"type": "text", "text": format!("a{i}")}]}));
        }
        let s = session_of(&json!({"id": "ses_2", "directory": "C:\\Users\\x\\proj\\"}), &json!({"messages": msgs})).unwrap();
        assert_eq!(s["turns"].as_array().unwrap().len(), MAX_TURNS);
        assert_eq!(s["cut"], 50);
        assert_eq!(s["turns"][0]["text"], "q50");
        assert_eq!(s["folder"], "proj");
        let big = "é".repeat(40 * 1024); // (80 KB a turn: each cut to 50 KB, then the earliest left out past 200 KB)
        let msgs: Vec<Value> = (0..6).map(|i| json!({"type": "user", "time": {"created": i}, "text": big})).collect();
        let s = session_of(&json!({"id": "ses_3"}), &json!({"messages": msgs})).unwrap();
        let turns = s["turns"].as_array().unwrap();
        assert!(turns.iter().all(|t| t["text"].as_str().unwrap().ends_with(CUT_MARK)));
        assert_eq!(turns.len(), 3);
        assert_eq!(s["cut"], 3);
        assert!(turns.iter().map(|t| t["text"].as_str().unwrap().len()).sum::<usize>() <= MAX_BYTES);
    }

    #[test]
    fn ids_and_folders() {
        assert!(session_of(&json!({"id": "../x"}), &json!({})).is_none());
        assert!(session_of(&json!({"id": ""}), &json!({})).is_none());
        assert!(session_of(&json!({}), &json!({})).is_none());
        assert_eq!(folder_name("/"), "");
        assert_eq!(folder_name("/a/b/"), "b");
        assert_eq!(folder_name("D:\\w\\cat"), "cat");
    }

    #[test]
    fn which_runs_make_sessions() {
        let here = std::env::temp_dir();
        let s = |v: &[&str]| run_makes_sessions(&v.iter().map(|x| x.to_string()).collect::<Vec<_>>(), &here);
        assert_eq!(s(&[]), Some(here.clone()));
        assert_eq!(s(&["-c"]), Some(here.clone()));
        assert_eq!(s(&["--session", "ses_1", "run", "hi"]), Some(here.clone()));
        assert_eq!(s(&["--standalone", "mini"]), Some(here.clone()));
        assert_eq!(s(&["session", "list"]), None);
        assert_eq!(s(&["models"]), None);
        assert_eq!(s(&["no/such/folder/here"]), None);
        assert_eq!(s(&["."]), Some(here.join(".")));
    }
}
