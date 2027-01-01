//! `askcat ask "QUESTION"` (or the question on stdin: `-`, or nothing given and stdin not a terminal): one question to the askcat
//! server, its answer's text printed as it's written; kept among the account's chats as askcat web keeps them (the same changes to
//! corecat's sync, and the server's chat API: /chat), unless `--temp`. A run that needs the person's approval isn't answered here: one
//! line says where to open it, and askcat ends with 3 (the chat waits on askcat web). No screen of its own: plain stdout, errors on stderr.

use crate::api::{now_ms, random_id, Api};
use serde_json::{json, Value};
use std::io::{IsTerminal, Read, Write};
use std::time::Duration;

const POLL: Duration = Duration::from_millis(200);
pub const USE: &str = "askcat ask [-m MODEL] [--temp] QUESTION…   (or the question on stdin: `-`, or `echo … | askcat ask`)";

pub struct Asked {
    pub model: Option<String>,
    pub temp: bool,
    pub words: String,
}

pub fn parse(args: &[String]) -> Result<Asked, String> {
    let (mut model, mut temp, mut words) = (None, false, vec![]);
    let mut it = args.iter();
    while let Some(a) = it.next() {
        match a.as_str() {
            "-m" | "--model" => model = Some(it.next().ok_or("-m: which model (`askcat models` lists them)")?.clone()),
            "--temp" => temp = true,
            "-h" | "--help" if words.is_empty() => return Err(USE.into()),
            _ => words.push(a.clone()),
        }
    }
    Ok(Asked { model, temp, words: words.join(" ") })
}

/// The question: the words given; `-`, or none with stdin not a terminal: stdin
pub fn question(words: &str) -> String {
    if words == "-" || (words.is_empty() && !std::io::stdin().is_terminal()) {
        let mut s = String::new();
        let _ = std::io::stdin().read_to_string(&mut s);
        return s.trim().to_string();
    }
    words.trim().to_string()
}

/// A new chat's first name (askcat's light model names it later, as on the web)
pub fn title_of(text: &str) -> String {
    let line = text.lines().map(str::trim).find(|l| !l.is_empty()).unwrap_or("New chat");
    if line.chars().count() > 60 { format!("{}…", line.chars().take(57).collect::<String>()) } else { line.to_string() }
}

/// Where a chat is opened on askcat web: ASKCAT_WEB if set, else askcat.ghyeok.com
pub fn chat_link(env_web: Option<&str>, id: &str) -> String {
    let web = env_web.map(str::trim).filter(|w| w.starts_with("https://") || w.starts_with("http://")).unwrap_or("https://askcat.ghyeok.com");
    format!("{}/#chat/{id}", web.trim_end_matches('/'))
}

/// How long a text is in UTF-16 units (as the server counts where an answer is)
fn units(s: &str) -> u64 {
    s.encode_utf16().count() as u64
}

/// What of `piece` (which begins at `from`) is past `have` units
pub fn past(piece: &str, from: u64, have: u64) -> String {
    if from >= have {
        return piece.to_string();
    }
    let skip = (have - from) as usize;
    let mut n = 0usize;
    for (i, ch) in piece.char_indices() {
        if n >= skip {
            return piece[i..].to_string();
        }
        n += ch.len_utf16();
    }
    String::new()
}

/// `askcat ask …`: its exit code (0 answered; 1 the answer failed; 3 it waits for the person's approval on askcat web)
pub fn run(api: &Api, model: &str, a: &Asked) -> Result<i32, String> {
    let text = question(&a.words);
    if text.is_empty() {
        return Err(format!("ask what? {USE}"));
    }
    let id = random_id();
    let now = now_ms();
    let answer_id = random_id();
    let answer_at = now + 1.0;
    let run = random_id();
    let mut body = json!({"run": run, "model": model, "messages": [{"role": "user", "content": text, "at": now}]});
    if a.temp {
        body["temp"] = json!(true);
    } else {
        // (the chat, at the top of the list, and the question, as askcat web makes them; the answer kept by the server as it ends)
        let top = api.get("/api/askcat/chats?limit=1").ok().and_then(|v| v["top"].as_f64()).unwrap_or(-1.0);
        let chat = json!({"k": "chat", "id": id, "title": title_of(&text), "model": model, "at": now, "think": false});
        let turn = json!({"id": random_id(), "role": "user", "content": text, "at": now});
        api.changes(vec![(random_id(), chat), (random_id(), json!({"k": "place", "id": id, "parent": null, "rank": top})), (random_id(), json!({"k": "turn", "chat": id, "turn": turn}))])?;
        body["keep"] = json!({"chat": id, "turn": {"id": answer_id, "at": answer_at}});
    }
    if let Some(z) = std::env::var("TZ").ok().filter(|z| z.contains('/')) {
        body["tz"] = json!(z);
    }
    api.post("/api/askcat/chat", &body)?;
    let (mut got, mut thought_at) = (String::new(), 0u64);
    let mut out = std::io::stdout();
    loop {
        let at = units(&got);
        let r = api.get(&format!("/api/askcat/chat/{run}?after={at}&tafter={thought_at}"))?;
        thought_at = r["tat"].as_u64().unwrap_or(0) + r["thought"].as_str().map_or(0, units);
        let piece = past(r["text"].as_str().unwrap_or(""), r["at"].as_u64().unwrap_or(at), at);
        if !piece.is_empty() {
            got.push_str(&piece);
            let _ = write!(out, "{piece}");
            let _ = out.flush();
        }
        if r["ask"].is_object() && !r["done"].as_bool().unwrap_or(false) {
            if !got.is_empty() && !got.ends_with('\n') {
                let _ = writeln!(out);
            }
            if a.temp {
                let _ = api.post(&format!("/api/askcat/chat/{run}/stop"), &json!({}));
                eprintln!("This needs your approval, which a temporary chat can't be given outside this run: ask again without --temp, then open it in askcat web.");
            } else {
                eprintln!("This needs your approval: open it in askcat web: {}", chat_link(std::env::var("ASKCAT_WEB").ok().as_deref(), &id));
            }
            return Ok(3);
        }
        if r["done"].as_bool().unwrap_or(false) {
            if !got.ends_with('\n') {
                let _ = writeln!(out);
            }
            let error = r.pointer("/error/message").and_then(Value::as_str).map(String::from);
            if !a.temp && !r["kept"].as_bool().unwrap_or(false) {
                // (the server didn't keep it among the chats: the page's own change, as askcat web sends it, under the id the server uses)
                let mut answer = json!({"id": answer_id, "role": "assistant", "content": got, "model": model, "at": answer_at});
                if let Some(e) = &error {
                    answer["error"] = json!(e);
                }
                let _ = api.changes(vec![(format!("answer-{answer_id}"), json!({"k": "turn", "chat": id, "turn": answer}))]);
            }
            return Ok(match error {
                Some(e) => {
                    eprintln!("askcat: {e}");
                    1
                }
                None => 0,
            });
        }
        std::thread::sleep(POLL);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn its_arguments() {
        let a = parse(&["-m".into(), "ollama/a".into(), "--temp".into(), "how".into(), "are".into(), "you".into()]).unwrap();
        assert_eq!((a.model.as_deref(), a.temp, a.words.as_str()), (Some("ollama/a"), true, "how are you"));
        assert!(parse(&["-m".into()]).is_err());
        assert_eq!(parse(&["-".into()]).unwrap().words, "-");
    }

    #[test]
    fn titles_links_and_pieces() {
        assert_eq!(title_of("\n  First line\nsecond"), "First line");
        assert_eq!(title_of(&"x".repeat(80)).chars().count(), 58);
        assert_eq!(chat_link(None, "c1"), "https://askcat.ghyeok.com/#chat/c1");
        assert_eq!(chat_link(Some("https://mine.test/"), "c1"), "https://mine.test/#chat/c1");
        assert_eq!(chat_link(Some("javascript:x"), "c1"), "https://askcat.ghyeok.com/#chat/c1");
        assert_eq!(past("hello", 0, 2), "llo");
        assert_eq!(past("llo", 2, 2), "llo");
        assert_eq!(past("😀b", 0, 2), "b");
    }
}
