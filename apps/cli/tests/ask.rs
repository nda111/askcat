//! `askcat ask` (src/ask.rs) against a stand-in askcat server on this computer: the chat made as askcat web makes it (its sync changes),
//! the answer printed as it's written, `-` and a pipe for the question, `--temp` keeping nothing, `-m`, an approval asked for (one line,
//! exit 3), a failed answer (exit 1).
use serde_json::{json, Value};
use std::io::{BufRead, BufReader, Read, Write};
use std::net::TcpListener;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::{Arc, Mutex};

const ANSWER: &str = "Hello **there**, café.";

#[derive(Default)]
struct Seen {
    ops: Vec<Value>,
    chats: Vec<Value>,
}

fn server() -> (String, Arc<Mutex<Seen>>) {
    let l = TcpListener::bind("127.0.0.1:0").unwrap();
    let at = format!("http://{}", l.local_addr().unwrap());
    let seen = Arc::new(Mutex::new(Seen::default()));
    let s2 = seen.clone();
    let asked: Arc<Mutex<std::collections::HashMap<String, String>>> = Arc::default();
    std::thread::spawn(move || {
        for s in l.incoming().flatten() {
            let mut r = BufReader::new(s.try_clone().unwrap());
            let mut first = String::new();
            if r.read_line(&mut first).is_err() {
                continue;
            }
            let mut len = 0usize;
            loop {
                let mut h = String::new();
                r.read_line(&mut h).unwrap();
                let h = h.trim_end();
                if h.is_empty() {
                    break;
                }
                if let Some((k, v)) = h.split_once(':') {
                    if k.eq_ignore_ascii_case("content-length") {
                        len = v.trim().parse().unwrap();
                    }
                }
            }
            let mut body = vec![0; len];
            r.read_exact(&mut body).unwrap();
            let body: Value = serde_json::from_slice(&body).unwrap_or(Value::Null);
            let mut parts = first.split_whitespace();
            let (method, full) = (parts.next().unwrap_or(""), parts.next().unwrap_or(""));
            let (path, query) = full.split_once('?').unwrap_or((full, ""));
            let q = |k: &str| query.split('&').find_map(|kv| kv.strip_prefix(&format!("{k}="))).unwrap_or("0").parse::<usize>().unwrap_or(0);
            let answer = match (method, path) {
                ("GET", "/api/askcat/v1/models") => json!({"data": [{"id": "ollama/a"}, {"id": "ollama/b"}]}),
                ("GET", "/api/askcat/chats") => json!({"chats": [], "top": 5}),
                ("POST", "/api/askcat/sync/ops") => {
                    s2.lock().unwrap().ops.extend(body["ops"].as_array().cloned().unwrap_or_default());
                    json!({"ok": true})
                }
                ("POST", "/api/askcat/chat") => {
                    let words = body["messages"][0]["content"].as_str().unwrap_or("").to_string();
                    asked.lock().unwrap().insert(body["run"].as_str().unwrap_or("").to_string(), words);
                    s2.lock().unwrap().chats.push(body);
                    json!({"ok": true})
                }
                ("POST", p) if p.ends_with("/stop") => json!({"ok": true}),
                ("GET", p) if p.starts_with("/api/askcat/chat/") => {
                    let run = p.trim_start_matches("/api/askcat/chat/");
                    let words = asked.lock().unwrap().get(run).cloned().unwrap_or_default();
                    let units: Vec<u16> = ANSWER.encode_utf16().collect();
                    let after = q("after").min(units.len());
                    let to = (after + 4).min(units.len());
                    let piece = String::from_utf16_lossy(&units[after..to]);
                    if words.contains("approval") {
                        json!({"at": after, "text": "", "tat": 0, "thought": "", "done": false, "ask": {"id": "card1", "tool": "move", "what": "Move a file"}})
                    } else if words.contains("fail") {
                        json!({"at": after, "text": "", "tat": 0, "thought": "", "done": true, "error": {"message": "the model is away"}, "kept": true})
                    } else {
                        json!({"at": after, "text": piece, "tat": 0, "thought": "", "done": to == units.len(), "kept": !words.contains("unkept"), "ask": null})
                    }
                }
                _ => json!({"detail": "no"}),
            };
            let text = answer.to_string();
            let mut s = s;
            let _ = write!(s, "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{text}", text.len());
        }
    });
    (at, seen)
}

fn home(at: &str, model: &str) -> PathBuf {
    let d = std::env::temp_dir().join(format!("askcat-ask-{}-{}", std::process::id(), at.rsplit(':').next().unwrap()));
    std::fs::create_dir_all(&d).unwrap();
    std::fs::write(d.join("config.json"), json!({"server": at, "token": "tok-1", "model": model}).to_string()).unwrap();
    d
}

fn ask(home: &Path, args: &[&str], stdin: Option<&str>) -> std::process::Output {
    let mut c = Command::new(env!("CARGO_BIN_EXE_askcat"));
    c.arg("ask").args(args).env("ASKCAT_CONFIG", home.join("config.json")).env_remove("ASKCAT_SERVER").env_remove("ASKCAT_TOKEN").env_remove("ASKCAT_MODEL")
        .env("ASKCAT_WEB", "https://askcat.example").stdout(Stdio::piped()).stderr(Stdio::piped()).stdin(Stdio::piped());
    let mut p = c.spawn().unwrap();
    let mut i = p.stdin.take().unwrap();
    if let Some(t) = stdin {
        i.write_all(t.as_bytes()).unwrap();
    }
    drop(i);
    p.wait_with_output().unwrap()
}

#[test]
fn one_question_answered_and_kept() {
    let (at, seen) = server();
    let h = home(&at, "ollama/b");
    let r = ask(&h, &["What", "is", "this?"], None);
    assert_eq!(r.status.code(), Some(0), "{r:?}");
    assert_eq!(String::from_utf8_lossy(&r.stdout), format!("{ANSWER}\n"));
    let s = std::mem::take(&mut *seen.lock().unwrap());
    let kinds: Vec<&str> = s.ops.iter().map(|o| o["body"]["k"].as_str().unwrap()).collect();
    assert_eq!(kinds, ["chat", "place", "turn"]);
    let chat = &s.ops[0]["body"];
    assert_eq!((chat["title"].as_str(), chat["model"].as_str()), (Some("What is this?"), Some("ollama/b")));
    assert_eq!(s.ops[1]["body"]["rank"], 5.0);
    assert_eq!(s.ops[2]["body"]["turn"]["content"], "What is this?");
    let b = &s.chats[0];
    assert_eq!(b["model"], "ollama/b");
    assert_eq!(b["keep"]["chat"], chat["id"]);
    assert!(b.get("temp").is_none());

    // (-m, and the question from stdin: `-`, or a pipe with no words)
    let r = ask(&h, &["-m", "ollama/a", "-"], Some("From stdin\nmore"));
    assert_eq!(r.status.code(), Some(0), "{r:?}");
    let r2 = ask(&h, &[], Some("Piped in"));
    assert_eq!(r2.status.code(), Some(0), "{r2:?}");
    let s = std::mem::take(&mut *seen.lock().unwrap());
    assert_eq!(s.chats[0]["model"], "ollama/a");
    assert_eq!(s.chats[0]["messages"][0]["content"], "From stdin\nmore");
    assert_eq!(s.chats[1]["messages"][0]["content"], "Piped in");

    // (--temp: nothing kept)
    let r = ask(&h, &["--temp", "Just", "once"], None);
    assert_eq!((r.status.code(), String::from_utf8_lossy(&r.stdout).to_string()), (Some(0), format!("{ANSWER}\n")));
    let s = std::mem::take(&mut *seen.lock().unwrap());
    assert!(s.ops.is_empty(), "{:?}", s.ops);
    assert_eq!(s.chats[0]["temp"], true);
    assert!(s.chats[0].get("keep").is_none());

    // (not kept by the server: the answer sent as the page would)
    let r = ask(&h, &["unkept", "one"], None);
    assert_eq!(r.status.code(), Some(0));
    let s = std::mem::take(&mut *seen.lock().unwrap());
    let last = &s.ops.last().unwrap()["body"];
    assert_eq!((last["k"].as_str(), last["turn"]["content"].as_str()), (Some("turn"), Some(ANSWER)));

    // (nothing asked)
    let r = ask(&h, &[], Some("  "));
    assert_eq!(r.status.code(), Some(1));
    assert!(String::from_utf8_lossy(&r.stderr).contains("ask what?"));
}

#[test]
fn approval_and_failure() {
    let (at, seen) = server();
    let h = home(&at, "");
    let r = ask(&h, &["This", "needs", "approval"], None);
    assert_eq!(r.status.code(), Some(3), "{r:?}");
    let s = std::mem::take(&mut *seen.lock().unwrap());
    let id = s.ops[0]["body"]["id"].as_str().unwrap().to_string();
    assert_eq!(s.chats[0]["model"], "ollama/a", "no default: the server's first, as askcat web picks it");
    let err = String::from_utf8_lossy(&r.stderr);
    assert_eq!(err.trim(), format!("This needs your approval: open it in askcat web: https://askcat.example/#chat/{id}"));
    assert!(r.stdout.is_empty());
    let r = ask(&h, &["--temp", "approval", "please"], None);
    assert_eq!(r.status.code(), Some(3));
    assert!(String::from_utf8_lossy(&r.stderr).contains("without --temp"));
    let r = ask(&h, &["This", "will", "fail"], None);
    assert_eq!(r.status.code(), Some(1));
    assert!(String::from_utf8_lossy(&r.stderr).contains("askcat: the model is away"));
}
