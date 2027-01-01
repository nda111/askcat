//! After an OpenCode run, its changed sessions sent to the askcat server (src/sync.rs): with a stand-in `opencode` (a shell script that
//! answers `session list` and `session export` from files, and logs how it was called) and a stand-in server on this computer that keeps
//! what it was sent. OpenCode's exit code is kept whatever happens; only what changed is sent; `--no-sync` and `--sync off` send nothing;
//! a server that can't be reached is one line on stderr.
#![cfg(unix)]

use serde_json::{json, Value};
use std::io::{BufRead, BufReader, Read, Write};
use std::net::TcpListener;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::{Arc, Mutex};

fn temp(name: &str) -> PathBuf {
    let d = std::env::temp_dir().join(format!("askcat-sync-{name}-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&d);
    std::fs::create_dir_all(&d).unwrap();
    d
}

type Got = Arc<Mutex<Vec<(String, String, Value)>>>;

/// A stand-in askcat server: /v1/models, and PUT /api/askcat/terminal/<id> kept; its address
fn server() -> (String, Got) {
    let l = TcpListener::bind("127.0.0.1:0").unwrap();
    let at = format!("http://{}", l.local_addr().unwrap());
    let got: Got = Arc::new(Mutex::new(vec![]));
    let g = got.clone();
    std::thread::spawn(move || {
        for s in l.incoming().flatten() {
            let mut r = BufReader::new(s.try_clone().unwrap());
            let mut first = String::new();
            if r.read_line(&mut first).is_err() {
                continue;
            }
            let (mut len, mut auth) = (0usize, String::new());
            loop {
                let mut h = String::new();
                r.read_line(&mut h).unwrap();
                let h = h.trim_end();
                if h.is_empty() {
                    break;
                }
                let (k, v) = h.split_once(':').unwrap_or((h, ""));
                match k.to_ascii_lowercase().as_str() {
                    "content-length" => len = v.trim().parse().unwrap(),
                    "authorization" => auth = v.trim().to_string(),
                    _ => {}
                }
            }
            let mut body = vec![0; len];
            r.read_exact(&mut body).unwrap();
            let mut parts = first.split_whitespace();
            let (method, path) = (parts.next().unwrap_or("").to_string(), parts.next().unwrap_or("").to_string());
            let answer = if path.ends_with("/v1/models") {
                json!({"data": [{"id": "ollama/a", "name": "a"}]})
            } else {
                g.lock().unwrap().push((method, path, json!({"auth": auth, "body": serde_json::from_slice::<Value>(&body).unwrap_or(Value::Null)})));
                json!({"ok": true})
            };
            let text = answer.to_string();
            let mut s = s;
            let _ = write!(s, "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{text}", text.len());
        }
    });
    (at, got)
}

/// The stand-in `opencode`: its list and exports from files in `dir`, each call logged in dir/calls; the run itself ends with 7
fn opencode(dir: &Path) -> PathBuf {
    let p = dir.join("opencode");
    let d = dir.display();
    std::fs::write(&p, format!(r#"#!/bin/sh
echo "$PWD|$*" >> {d}/calls
[ "$1" = --standalone ] && shift
if [ "$1" = session ] && [ "$2" = list ]; then cat {d}/list.json; exit 0; fi
if [ "$1" = session ] && [ "$2" = export ]; then cat {d}/export-$3.json; exit 0; fi
exit 7
"#)).unwrap();
    use std::os::unix::fs::PermissionsExt;
    std::fs::set_permissions(&p, std::fs::Permissions::from_mode(0o755)).unwrap();
    p
}

fn sessions(dir: &Path, updated: &[(&str, u64)]) {
    let list: Vec<Value> = updated.iter().map(|(id, u)| json!({"id": id, "title": format!("About {id}"), "created": 1000, "updated": u, "projectId": "p", "directory": "/home/someone/work/catproj"})).collect();
    std::fs::write(dir.join("list.json"), Value::Array(list).to_string()).unwrap();
    for (id, _) in updated {
        let e = json!({"info": {"id": id, "title": format!("About {id}"), "location": {"directory": "/home/someone/work/catproj"}}, "messages": [
            {"type": "user", "time": {"created": 1000}, "text": format!("hello {id}")},
            {"type": "assistant", "time": {"created": 2000}, "content": [{"type": "tool", "name": "read", "state": {"status": "completed", "input": {"path": "/home/someone/work/catproj/a.txt"}, "output": "FILE BODY"}}, {"type": "text", "text": "**Hi**"}]}]});
        std::fs::write(dir.join(format!("export-{id}.json")), e.to_string()).unwrap();
    }
}

fn askcat(home: &Path, oc: &Path, cwd: &Path, args: &[&str]) -> std::process::Output {
    Command::new(env!("CARGO_BIN_EXE_askcat")).args(args).current_dir(cwd)
        .env("ASKCAT_CONFIG", home.join("config.json")).env("ASKCAT_OPENCODE", oc).env("ASKCAT_MCP", "true").env_remove("ASKCAT_SERVER").env_remove("ASKCAT_TOKEN")
        .stdin(std::process::Stdio::null()).output().unwrap()
}

fn calls(dir: &Path) -> Vec<String> {
    let t = std::fs::read_to_string(dir.join("calls")).unwrap_or_default();
    let _ = std::fs::remove_file(dir.join("calls"));
    t.lines().map(|l| l.split_once('|').map(|x| x.1).unwrap_or(l).to_string()).collect()
}

#[test]
fn sessions_sent_after_a_run() {
    let (at, got) = server();
    let home = temp("home");
    let proj = temp("proj");
    let oc = opencode(&home);
    std::fs::write(home.join("config.json"), json!({"server": at, "token": "tok-123", "model": "", "harness": ""}).to_string()).unwrap();
    sessions(&home, &[("ses_a", 5000), ("ses_b", 4000)]);

    let r = askcat(&home, &oc, &proj, &[]);
    assert_eq!(r.status.code(), Some(7), "OpenCode's exit code kept: {r:?}");
    assert_eq!(calls(&home), ["--standalone", "--standalone session list --format json -n 100", "--standalone session export ses_a", "--standalone session export ses_b"]);
    let sent = std::mem::take(&mut *got.lock().unwrap());
    assert_eq!(sent.len(), 2, "{sent:?}");
    let (method, path, b) = &sent[0];
    assert_eq!((method.as_str(), path.as_str()), ("PUT", "/api/askcat/terminal/ses_a"));
    assert_eq!(b["auth"], "Bearer tok-123");
    let body = &b["body"];
    assert_eq!(body["folder"], "catproj");
    assert_eq!(body["title"], "About ses_a");
    assert_eq!(body["turns"], json!([{"role": "person", "text": "hello ses_a", "at": 1.0}, {"role": "answer", "text": "[tool: read]\n\n**Hi**", "at": 2.0}]));
    let all = body.to_string();
    assert!(!all.contains("/home/someone") && !all.contains("FILE BODY") && !all.contains("a.txt"), "{all}");
    assert!(r.stderr.is_empty() || !String::from_utf8_lossy(&r.stderr).contains("weren't sent"), "{r:?}");

    // (nothing changed: nothing sent; one changed: only it)
    askcat(&home, &oc, &proj, &[]);
    assert!(got.lock().unwrap().is_empty());
    sessions(&home, &[("ses_a", 5000), ("ses_b", 4500)]);
    askcat(&home, &oc, &proj, &["run", "hi"]);
    let sent = std::mem::take(&mut *got.lock().unwrap());
    assert_eq!(sent.iter().map(|x| x.1.as_str()).collect::<Vec<_>>(), ["/api/askcat/terminal/ses_b"]);
    calls(&home);

    // (--no-sync, OpenCode's own commands that make no session, and the setting off: OpenCode never asked for its sessions)
    sessions(&home, &[("ses_a", 6000)]);
    let r = askcat(&home, &oc, &proj, &["--no-sync"]);
    assert_eq!(r.status.code(), Some(7));
    assert_eq!(calls(&home), ["--standalone"]);
    askcat(&home, &oc, &proj, &["session", "list"]);
    assert_eq!(calls(&home), ["--standalone session list"]);
    let r = askcat(&home, &oc, &proj, &["code", "--sync", "off"]);
    assert!(r.status.success() && String::from_utf8_lossy(&r.stdout).contains("aren't sent"), "{r:?}");
    let saved: Value = serde_json::from_str(&std::fs::read_to_string(home.join("config.json")).unwrap()).unwrap();
    assert_eq!((saved["sync"].clone(), saved["token"].clone()), (json!(false), json!("tok-123")));
    askcat(&home, &oc, &proj, &[]);
    assert_eq!(calls(&home), ["--standalone"]);
    assert!(got.lock().unwrap().is_empty());
    askcat(&home, &oc, &proj, &["code", "--sync", "on"]);

}

#[test]
fn server_away_after_the_run() {
    // (the server answers the models, then is gone before the sending: OpenCode's code kept, one line said)
    let l = TcpListener::bind("127.0.0.1:0").unwrap();
    let at = format!("http://{}", l.local_addr().unwrap());
    std::thread::spawn(move || {
        if let Some(s) = l.incoming().flatten().next() {
            let mut r = BufReader::new(s.try_clone().unwrap());
            let mut line = String::new();
            while r.read_line(&mut line).is_ok() && line != "\r\n" {
                line.clear();
            }
            let text = json!({"data": [{"id": "ollama/a"}]}).to_string();
            let mut s = s;
            let _ = write!(s, "HTTP/1.1 200 OK\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{text}", text.len());
        }
        drop(l); // (and no more: the port is shut)
    });
    let home = temp("away");
    let proj = temp("away-proj");
    let oc = opencode(&home);
    std::fs::write(home.join("config.json"), json!({"server": at, "token": "tok-9"}).to_string()).unwrap();
    sessions(&home, &[("ses_c", 1)]);
    let r = askcat(&home, &oc, &proj, &[]);
    assert_eq!(r.status.code(), Some(7), "{r:?}");
    let err = String::from_utf8_lossy(&r.stderr);
    let said: Vec<&str> = err.lines().filter(|l| l.contains("weren't sent")).collect();
    assert_eq!(said.len(), 1, "{err}");
    assert!(said[0].contains("could not be reached"), "{err}");
    assert!(!home.join("sent-sessions.json").exists(), "nothing marked as sent");
}
