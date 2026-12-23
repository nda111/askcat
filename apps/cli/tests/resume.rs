//! `askcat -c`, `askcat -r` and `askcat open` against a made-up askcat server (plain mode: stdin isn't a terminal here), and
//! `askcat code --with opencode --web` with a made-up `opencode` and `tailscale`. The server is in this file, on 127.0.0.1, on the first
//! free port from 8910 (no other test of askcat's uses 8910–8939; never 8070 or 8080). No model, no key, nothing on the network.

use serde_json::{json, Value};
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::{Arc, Mutex};

#[derive(Default)]
struct State {
    chats: Vec<Value>,
    /// what was sent: (method, path, body)
    got: Vec<(String, String, Value)>,
    runs: Vec<(String, String)>,
}

fn free_port(from: u16) -> (TcpListener, u16) {
    for p in from..8940 {
        if let Ok(l) = TcpListener::bind(("127.0.0.1", p)) {
            return (l, p);
        }
    }
    panic!("no free port in {from}–8939");
}

fn reply(s: &mut TcpStream, code: u16, v: &Value) {
    let body = v.to_string();
    let _ = write!(s, "HTTP/1.1 {code} X\r\nContent-Type: application/json\r\nContent-Length: {}\r\n\r\n{body}", body.len());
}

fn query(path: &str, k: &str) -> String {
    path.split_once('?').map(|(_, q)| q).unwrap_or("").split('&').find_map(|kv| kv.strip_prefix(&format!("{k}="))).map(|v| v.replace('+', " ").replace("%20", " ")).unwrap_or_default()
}

fn handle(st: &Arc<Mutex<State>>, method: &str, path: &str, body: Value) -> (u16, Value) {
    let mut s = st.lock().unwrap();
    s.got.push((method.into(), path.into(), body.clone()));
    let bare = path.split('?').next().unwrap();
    match (method, bare) {
        ("GET", "/api/core/me") => (200, json!({"username": "boss"})),
        ("GET", "/api/askcat/v1/models") => (200, json!({"data": [{"id": "fake/m1", "name": "m1", "default": true, "context_window": 8192}]})),
        ("GET", "/api/askcat/chats") => {
            let q = query(path, "q").to_lowercase();
            let mut list: Vec<Value> = s
                .chats
                .iter()
                .filter(|c| q.is_empty() || c["title"].as_str().unwrap().to_lowercase().contains(&q))
                .map(|c| json!({"id": c["id"], "title": c["title"], "model": c["model"], "at": c["at"], "turns": c["turns"].as_array().unwrap().len(), "first": c["turns"][0]["content"]}))
                .collect();
            list.sort_by(|a, b| b["at"].as_f64().partial_cmp(&a["at"].as_f64()).unwrap());
            let limit: usize = query(path, "limit").parse().unwrap_or(50);
            list.truncate(limit);
            (200, json!({"chats": list, "more": false, "top": -1}))
        }
        ("GET", p) if p.starts_with("/api/askcat/chats/") => match s.chats.iter().find(|c| c["id"] == p["/api/askcat/chats/".len()..]) {
            Some(c) => (200, c.clone()),
            None => (404, json!({"detail": "no such chat"})),
        },
        ("POST", "/api/askcat/sync/ops") => {
            for op in body["ops"].as_array().unwrap() {
                let b = &op["body"];
                if b["k"] == "turn" {
                    if let Some(c) = s.chats.iter_mut().find(|c| c["id"] == b["chat"]) {
                        c["turns"].as_array_mut().unwrap().push(b["turn"].clone());
                    }
                }
            }
            (200, json!({"ok": true}))
        }
        ("POST", "/api/askcat/chat") => {
            let last = body["messages"].as_array().unwrap().last().unwrap()["content"].as_str().unwrap_or("").to_string();
            s.runs.push((body["run"].as_str().unwrap().to_string(), format!("echo: {last}")));
            (200, json!({"ok": true}))
        }
        ("GET", p) if p.starts_with("/api/askcat/chat/") => {
            let run = &p["/api/askcat/chat/".len()..];
            let text = s.runs.iter().find(|(r, _)| r == run).map(|(_, t)| t.clone()).unwrap_or_default();
            let after: usize = query(path, "after").parse().unwrap_or(0);
            let piece = if after == 0 { text } else { String::new() };
            (200, json!({"at": after, "text": piece, "tat": 0, "thought": "", "done": true, "kept": true, "waiting": null, "ask": null, "usage": {"prompt_tokens": 12}, "said": [], "web": null, "work": null}))
        }
        _ => (404, json!({"detail": "not here"})),
    }
}

fn serve(l: TcpListener, st: Arc<Mutex<State>>) {
    std::thread::spawn(move || {
        for conn in l.incoming() {
            let Ok(mut c) = conn else { continue };
            let st = st.clone();
            std::thread::spawn(move || {
                let mut r = BufReader::new(c.try_clone().unwrap());
                loop {
                    let mut line = String::new();
                    if r.read_line(&mut line).unwrap_or(0) == 0 {
                        return;
                    }
                    let mut parts = line.split_whitespace();
                    let (method, path) = (parts.next().unwrap_or("").to_string(), parts.next().unwrap_or("").to_string());
                    let mut len = 0usize;
                    loop {
                        let mut h = String::new();
                        if r.read_line(&mut h).unwrap_or(0) == 0 {
                            return;
                        }
                        if h == "\r\n" {
                            break;
                        }
                        if let Some(v) = h.to_ascii_lowercase().strip_prefix("content-length:") {
                            len = v.trim().parse().unwrap_or(0);
                        }
                    }
                    let mut b = vec![0u8; len];
                    let _ = r.read_exact(&mut b);
                    let body: Value = serde_json::from_slice(&b).unwrap_or(Value::Null);
                    let (code, v) = handle(&st, &method, &path, body);
                    reply(&mut c, code, &v);
                }
            });
        }
    });
}

struct Fake {
    url: String,
    st: Arc<Mutex<State>>,
    dir: PathBuf,
}

fn fake() -> Fake {
    let (l, port) = free_port(8910);
    let st = Arc::new(Mutex::new(State::default()));
    st.lock().unwrap().chats = vec![
        json!({"id": "c-old", "title": "Trip to Jeju", "record_title": "Trip to Jeju", "model": "fake/m1", "at": 1000.0, "mode": "plan", "apps": ["dbcat"], "reads": ["tabcat"], "levels": {"dbcat": "read"}, "skills": ["*"],
               "turns": [{"id": "t1", "role": "user", "content": "plan a trip to Jeju", "at": 900.0}, {"id": "t2", "role": "assistant", "content": "Day 1: Hallasan", "model": "fake/m1", "at": 950.0}]}),
        json!({"id": "c-new", "title": "Newest chat", "record_title": "Newest chat", "model": "fake/m1", "at": 2000.0,
               "turns": [{"id": "t3", "role": "user", "content": "what is a cat", "at": 1900.0}, {"id": "t4", "role": "assistant", "content": "A small animal.", "model": "fake/m1", "at": 1950.0}]}),
    ];
    serve(l, st.clone());
    let dir = std::env::temp_dir().join(format!("askcat-resume-{}-{port}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    Fake { url: format!("http://127.0.0.1:{port}"), st, dir }
}

fn askcat(f: &Fake, args: &[&str], stdin: &str, env: &[(&str, &str)]) -> (i32, String, String) {
    let mut cmd = Command::new(env!("CARGO_BIN_EXE_askcat"));
    cmd.args(args)
        .env("ASKCAT_CONFIG", f.dir.join("config.json"))
        .env("ASKCAT_SERVER", &f.url)
        .env("ASKCAT_TOKEN", "test-token")
        .env("ASKCAT_MCP", "/bin/true")
        .env_remove("ASKCAT_MODEL")
        .env("NO_COLOR", "1")
        .current_dir(&f.dir)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    for (k, v) in env {
        cmd.env(k, v);
    }
    let mut ch = cmd.spawn().unwrap();
    ch.stdin.take().unwrap().write_all(stdin.as_bytes()).unwrap();
    let out = ch.wait_with_output().unwrap();
    (out.status.code().unwrap_or(-1), String::from_utf8_lossy(&out.stdout).into_owned(), String::from_utf8_lossy(&out.stderr).into_owned())
}

fn sent_chat(f: &Fake) -> Vec<Value> {
    f.st.lock().unwrap().got.iter().filter(|(m, p, _)| m == "POST" && p == "/api/askcat/chat").map(|(_, _, b)| b.clone()).collect()
}

#[test]
fn continue_goes_on_with_the_newest_chat() {
    let f = fake();
    let (code, out, err) = askcat(&f, &["-c"], "and a dog?\n", &[]);
    assert_eq!(code, 0, "{out}\n{err}");
    assert!(out.contains("what is a cat") && out.contains("A small animal."), "its turns printed first: {out}");
    assert!(out.contains("echo: and a dog?"), "{out}");
    let sent = sent_chat(&f);
    assert_eq!(sent.len(), 1);
    assert_eq!(sent[0]["keep"]["chat"], "c-new");
    let msgs = sent[0]["messages"].as_array().unwrap();
    assert_eq!(msgs.len(), 3, "the chat's turns sent again, and the new one: {msgs:?}");
    assert!(sent[0].get("mode").is_none(), "no mode in its record: the account's");
    let c = f.st.lock().unwrap().chats.iter().find(|c| c["id"] == "c-new").cloned().unwrap();
    assert_eq!(c["turns"].as_array().unwrap().len(), 3, "the question kept in the chat (the answer is the server's to keep)");
    let _ = std::fs::remove_dir_all(&f.dir);
}

#[test]
fn resume_searches_picks_and_sends_the_chats_menus() {
    let f = fake();
    let (code, out, err) = askcat(&f, &["--resume"], "jeju\n1\nwhich beach?\n", &[]);
    assert_eq!(code, 0, "{out}\n{err}");
    assert!(err.contains("Trip to Jeju") && err.contains("Newest chat"), "the list first, newest first: {err}");
    assert!(err.find("Newest chat") < err.find("Trip to Jeju"), "{err}");
    assert!(err.contains("plan a trip to Jeju"), "with its first line: {err}");
    assert!(out.contains("Day 1: Hallasan") && out.contains("echo: which beach?"), "{out}");
    let sent = sent_chat(&f);
    assert_eq!(sent[0]["keep"]["chat"], "c-old");
    assert_eq!((&sent[0]["mode"], &sent[0]["apps"], &sent[0]["reads"], &sent[0]["skills"]), (&json!("plan"), &json!(["dbcat"]), &json!(["tabcat"]), &json!(["*"])), "as the web sends them");
    assert_eq!(&sent[0]["app_levels"], &json!({"dbcat": "read"}), "each app's level, as the web sends it");
    // (Enter alone: the newest)
    let (code, out, _) = askcat(&f, &["-r"], "\n", &[]);
    assert_eq!(code, 0);
    assert!(out.contains("what is a cat"), "{out}");
    let _ = std::fs::remove_dir_all(&f.dir);
}

#[test]
fn open_still_takes_an_id_and_plain_is_kept_for_pipes() {
    let f = fake();
    let (code, out, err) = askcat(&f, &["open", "c-old", "--plain"], "", &[]);
    assert_eq!(code, 0, "{err}");
    assert!(out.contains("plan a trip to Jeju") && !out.contains('\x1b'), "plain: no screen, no escapes: {out:?}");
    let (code, _, err) = askcat(&f, &["open", "nope"], "", &[]);
    assert_eq!(code, 1);
    assert!(err.contains("no such chat"), "{err}");
    let (code, out, _) = askcat(&f, &["ask", "hi", "there"], "", &[]);
    assert_eq!(code, 0);
    assert!(out.contains("echo: hi there"), "{out}");
    let _ = std::fs::remove_dir_all(&f.dir);
}

fn script(at: &Path, body: &str) -> PathBuf {
    std::fs::write(at, format!("#!/bin/sh\n{body}\n")).unwrap();
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        std::fs::set_permissions(at, std::fs::Permissions::from_mode(0o755)).unwrap();
    }
    at.to_path_buf()
}

#[test]
fn code_web_starts_opencode_serve_on_localhost_with_a_password() {
    let f = fake();
    let (hold, port) = free_port(8925);
    drop(hold);
    let work = f.dir.join("project");
    std::fs::create_dir_all(&work).unwrap();
    let seen = f.dir.join("seen.txt");
    // (a made-up opencode: what it was given, and whether the skill was there while it ran)
    let oc = script(
        &f.dir.join("opencode"),
        &format!(
            "{{ echo \"args=$*\"; echo \"cwd=$(pwd)\"; echo \"pw=$OPENCODE_SERVER_PASSWORD\"; echo \"pw2=$OPENCODE_PASSWORD\"; echo \"conf=$OPENCODE_CONFIG_CONTENT\"; echo \"tok=$ASKCAT_TOKEN\"; [ -f .opencode/skills/csw-studio/SKILL.md ] && echo skill=yes; }} > {}",
            seen.display()
        ),
    );
    let ts = script(&f.dir.join("tailscale"), &format!("echo '{{\"Web\": {{\"box.example.ts.net:10016\": {{\"Handlers\": {{\"/\": {{\"Proxy\": \"http://127.0.0.1:{port}\"}}}}}}}}}}'"));
    let env = [("ASKCAT_OPENCODE", oc.to_str().unwrap()), ("ASKCAT_TAILSCALE", ts.to_str().unwrap())];
    let p = port.to_string();
    let (code, out, err) = askcat(&f, &["code", "--with", "opencode", "--web", "--port", &p, "project"], "", &env);
    assert_eq!(code, 0, "{out}\n{err}");
    let s = std::fs::read_to_string(&seen).unwrap();
    assert!(s.contains(&format!("args=serve --hostname 127.0.0.1 --port {port} --cors https://box.example.ts.net:10016")), "{s}");
    assert!(s.contains(&format!("cwd={}", work.canonicalize().unwrap().display())), "{s}");
    let pw = s.lines().find_map(|l| l.strip_prefix("pw=")).unwrap().to_string();
    assert_eq!(pw.len(), 32);
    assert!(s.contains(&format!("pw2={pw}")), "{s}");
    assert!(out.contains(&format!("password  {pw}")) && out.matches(&pw).count() == 1, "printed once: {out}");
    assert!(out.contains("open      https://box.example.ts.net:10016") && out.contains("(Tailscale serve points it at port"), "{out}");
    assert!(out.contains(&format!("opencode --server http://127.0.0.1:{port}")), "{out}");
    assert!(s.contains(&format!("\"baseURL\":\"{}/api/askcat/v1\"", f.url)) && s.contains("tok=test-token"), "{s}");
    assert!(s.contains("skill=yes") && !work.join(".opencode").exists(), "the skill there while it ran, then taken away");
    // (no serve entry for the port: this computer's address)
    let none = script(&f.dir.join("tailscale-none"), "echo '{}'");
    let (code, out, _) = askcat(&f, &["code", "--with", "opencode", "--web", "--port", &p], "", &[("ASKCAT_OPENCODE", oc.to_str().unwrap()), ("ASKCAT_TAILSCALE", none.to_str().unwrap())]);
    assert_eq!(code, 0);
    assert!(out.contains(&format!("open      http://127.0.0.1:{port}   (this computer only)")), "{out}");
    assert!(!std::fs::read_to_string(&seen).unwrap().contains("--cors"));
    // the port taken: refused
    let held = TcpListener::bind(("127.0.0.1", port)).unwrap();
    let (code, _, err) = askcat(&f, &["code", "--with", "opencode", "--web", "--port", &p], "", &env);
    assert_eq!(code, 1);
    assert!(err.contains(&format!("port {port} is taken")), "{err}");
    drop(held);
    // never another host; OpenCode only
    let (code, _, err) = askcat(&f, &["code", "--with", "opencode", "--web", "--port", &p, "--hostname", "0.0.0.0"], "", &env);
    assert_eq!(code, 2);
    assert!(err.contains("127.0.0.1 only"), "{err}");
    let (code, _, err) = askcat(&f, &["code", "--with", "claude", "--web"], "", &env);
    assert_eq!(code, 2);
    assert!(err.contains("--web is OpenCode's"), "{err}");
    let _ = std::fs::remove_dir_all(&f.dir);
}
