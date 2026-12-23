//! A chat in the terminal: kept among the account's askcat chats as askcat-web keeps them (the same changes to corecat's sync), answered
//! by the server's chat API (/chat: the server's tools, web search and memory as on the web), the answer read as it's written.

use crate::api::{now_ms, random_id, Api};
use serde_json::{json, Value};
use std::collections::BTreeMap;
use std::io::Write;
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::Duration;

/// Ctrl-C while an answer is being written: it's stopped (the server keeps what there is). Anywhere else: the program ends
pub static WRITING: AtomicBool = AtomicBool::new(false);
pub static STOP: AtomicBool = AtomicBool::new(false);
const POLL: Duration = Duration::from_millis(200);

#[derive(Clone, Debug)]
pub struct Chat {
    pub id: Option<String>,
    pub title: String,
    pub model: String,
    pub at: f64,
    /// what the model is sent again: [{role, content, at, files}]
    pub turns: Vec<Value>,
    /// the chat's permission mode (ask, read, plan, all); None: a new chat's, the account's default
    pub mode: Option<String>,
    /// the other apps' tools turned on (its Apps menu), and those something was attached from (`reads`: their reading tools only); each
    /// app's "read" (Read only) or "all", as set in the menu (`levels`; one not set: the model's default): see `access`
    pub apps: Vec<String>,
    pub reads: Vec<String>,
    pub levels: BTreeMap<String, String>,
    /// the outside MCP servers turned on, each "read" or "all" (mcpout.py)
    pub mcp: BTreeMap<String, String>,
    /// the skills it has on (names, or "*" for all)
    pub skills: Vec<String>,
    /// as the record keeps them, sent with each question as the web sends them
    pub think: Value,
    pub web: Option<String>,
    pub work: bool,
}

/// How far a chat may use an app's tools (the web's Apps menu): kept in one place, as the shape of the chat's record for it may change
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Access {
    Off,
    Read,
    All,
}

impl Access {
    pub fn label(self) -> &'static str {
        match self {
            Access::Off => "off",
            Access::Read => "read only",
            Access::All => "all",
        }
    }
    pub fn next(self) -> Access {
        match self {
            Access::Off => Access::Read,
            Access::Read => Access::All,
            Access::All => Access::Off,
        }
    }
}

impl Chat {
    pub fn new(model: &str) -> Chat {
        Chat { id: None, title: String::new(), model: model.to_string(), at: 0.0, turns: vec![], mode: None, apps: vec![], reads: vec![], levels: BTreeMap::new(), mcp: BTreeMap::new(), skills: vec![], think: json!(false), web: None, work: false }
    }

    /// One of the account's chats, to go on with
    pub fn open(api: &Api, id: &str) -> Result<Chat, String> {
        let c = api.chat(id)?;
        let names = |k: &str| -> Vec<String> { c[k].as_array().map(|a| a.iter().filter_map(|x| x.as_str().map(String::from)).collect()).unwrap_or_default() };
        let levels = |k: &str| -> BTreeMap<String, String> {
            c[k].as_object().map(|o| o.iter().filter_map(|(n, v)| v.as_str().filter(|v| *v == "read" || *v == "all").map(|v| (n.clone(), v.to_string()))).collect()).unwrap_or_default()
        };
        Ok(Chat {
            id: Some(id.to_string()),
            title: c["record_title"].as_str().or(c["title"].as_str()).unwrap_or("").to_string(),
            model: c["model"].as_str().unwrap_or("").to_string(),
            at: c["at"].as_f64().unwrap_or(0.0),
            turns: c["turns"].as_array().cloned().unwrap_or_default(),
            mode: c["mode"].as_str().map(String::from),
            apps: names("apps"),
            reads: names("reads"),
            levels: levels("levels"),
            mcp: levels("mcp"),
            skills: names("skills"),
            think: c.get("think").cloned().unwrap_or(json!(false)),
            web: c["web"].as_str().map(String::from),
            work: c["work"].as_bool().unwrap_or(false),
        })
    }

    /// An app's access in this chat, as the web's Apps menu has it (apptools.level): on (`apps`) at its level, set or else the model's
    /// default (`local`: the server's own model, Read only; an outside one's, All); only attached from (`reads`): Read only
    pub fn access(&self, app: &str, local: bool) -> Access {
        if self.apps.iter().any(|a| a == app) {
            match self.levels.get(app).map(String::as_str) {
                Some("all") => Access::All,
                Some("read") => Access::Read,
                _ if local => Access::Read,
                _ => Access::All,
            }
        } else if self.reads.iter().any(|a| a == app) {
            Access::Read
        } else {
            Access::Off
        }
    }

    /// An app's access changed (see `menus` for the record's fields): on at a level, or off (also no more as one attached from)
    pub fn set_access(&mut self, app: &str, to: Access) {
        self.apps.retain(|a| a != app);
        match to {
            Access::Off => self.reads.retain(|a| a != app),
            Access::Read | Access::All => {
                self.apps.push(app.to_string());
                self.levels.insert(app.to_string(), if to == Access::All { "all" } else { "read" }.to_string());
            }
        }
        self.apps.sort();
    }

    /// An outside MCP server's access in this chat (off by default)
    pub fn mcp_access(&self, server: &str) -> Access {
        match self.mcp.get(server).map(String::as_str) {
            Some("all") => Access::All,
            Some(_) => Access::Read,
            None => Access::Off,
        }
    }

    pub fn set_mcp_access(&mut self, server: &str, to: Access) {
        match to {
            Access::Off => self.mcp.remove(server),
            Access::Read => self.mcp.insert(server.to_string(), "read".into()),
            Access::All => self.mcp.insert(server.to_string(), "all".into()),
        };
    }

    /// The chat's record as a change of it (corecat's sync): its name and model, and `more` (mode, apps, skills…)
    pub fn change(&self, more: Value) -> Value {
        let mut c = json!({"k": "chat", "id": self.id, "title": self.title, "model": self.model, "at": self.at});
        if let Some(m) = more.as_object() {
            for (k, v) in m {
                c[k] = v.clone();
            }
        }
        c
    }

    /// What the apps' and skills' menus have on, as the record and /chat take them
    pub fn menus(&self) -> Value {
        json!({"apps": self.apps, "reads": self.reads, "levels": self.levels, "mcp": self.mcp, "skills": self.skills})
    }

    fn last_at(&self) -> f64 {
        self.turns.iter().filter_map(|t| t["at"].as_f64()).fold(self.at, f64::max)
    }

    /// The turns as the model is sent them (as askcat-web's asMsg): none that failed or is empty; a person's files as parts
    fn messages(&self) -> Vec<Value> {
        self.turns
            .iter()
            .filter(|t| t.get("error").is_none() && (t["content"].as_str().is_some_and(|s| !s.is_empty()) || t["files"].as_array().is_some_and(|f| !f.is_empty())))
            .map(|t| {
                let role = t["role"].as_str().unwrap_or("user");
                let text = t["content"].as_str().unwrap_or("").to_string();
                let text = match t["quote"].as_str() {
                    Some(q) if role == "user" => format!("{}\n\n{text}", q.lines().map(|l| format!("> {l}")).collect::<Vec<_>>().join("\n")),
                    _ => text,
                };
                if role == "assistant" {
                    return json!({"role": role, "content": if t.get("sources").is_some() { uncited(&text) } else { text }});
                }
                let files = t["files"].as_array().cloned().unwrap_or_default();
                if role != "user" || files.is_empty() {
                    return json!({"role": role, "content": text, "at": t["at"]});
                }
                let mut parts = vec![json!({"type": "text", "text": text})];
                for f in files {
                    let mut p = json!({"type": "askcat_file", "node": f["node"]});
                    if f["type"].as_str().is_some_and(|x| x.starts_with("image/")) {
                        p["picture"] = json!(true);
                    }
                    parts.push(p);
                }
                json!({"role": role, "content": parts, "at": t["at"]})
            })
            .collect()
    }

    /// The person's words (and files) put in the chat, then answered; the answer printed as it comes. The chat is made on the first
    pub fn send(&mut self, api: &Api, text: &str, attach: &[PathBuf]) -> Result<(), String> {
        self.send_to(api, text, attach, &mut Plain::default())
    }

    /// As `send`, the answer told to `sink` as it comes (the screen's, or the plain one's)
    pub fn send_to(&mut self, api: &Api, text: &str, attach: &[PathBuf], sink: &mut dyn Sink) -> Result<(), String> {
        if self.model.is_empty() {
            return Err("no model: pick one with /model (or `askcat model <id>`)".into());
        }
        let mut files = vec![];
        for p in attach {
            sink.update(api, "", Update::Sending(p.display().to_string()));
            let f = api.upload(p);
            sink.update(api, "", Update::Sent);
            files.push(f?);
        }
        let new = self.id.is_none();
        let id = self.id.clone().unwrap_or_else(random_id);
        let now = now_ms().max(self.last_at() + 1.0);
        if new {
            self.title = title_of(text, &files);
        }
        let mut chat = json!({"k": "chat", "id": id, "title": self.title, "model": self.model, "at": now});
        if new {
            chat["think"] = json!(false);
            if let Some(m) = &self.mode {
                chat["mode"] = json!(m);
            }
            for (k, v) in [("apps", &self.apps), ("reads", &self.reads), ("skills", &self.skills)] {
                if !v.is_empty() {
                    chat[k] = json!(v);
                }
            }
            for (k, v) in [("levels", &self.levels), ("mcp", &self.mcp)] {
                if !v.is_empty() {
                    chat[k] = json!(v);
                }
            }
        }
        let mut ops = vec![(random_id(), chat)];
        if new {
            let top = api.chats("", 1).ok().and_then(|v| v["top"].as_f64()).unwrap_or(-1.0);
            ops.push((random_id(), json!({"k": "place", "id": id, "parent": null, "rank": top})));
        }
        let mut turn = json!({"id": random_id(), "role": "user", "content": text, "at": now});
        if !files.is_empty() {
            turn["files"] = json!(files);
        }
        ops.push((random_id(), json!({"k": "turn", "chat": id, "turn": turn})));
        api.changes(ops)?;
        self.id = Some(id.clone());
        self.at = now;
        self.turns.push(turn);

        let answer_id = random_id();
        let answer_at = now_ms().max(now + 1.0);
        let run = random_id();
        let body = self.body(&run, &id, &answer_id, answer_at);
        api.post("/api/askcat/chat", &body)?;
        let got = follow(api, &run, sink)?;
        let content = got["content"].as_str().unwrap_or("").to_string();
        let mut answer = json!({"id": answer_id, "role": "assistant", "content": content, "model": self.model, "at": answer_at});
        if let Some(e) = got["error"].as_str() {
            answer["error"] = json!(e);
        }
        if !got["thought"].as_str().unwrap_or("").is_empty() {
            answer["thought"] = got["thought"].clone();
        }
        if !got["kept"].as_bool().unwrap_or(true) {
            // (the server didn't keep it among the chats: the page's own change, as askcat-web sends it, under the same id the server uses)
            api.changes(vec![(format!("answer-{answer_id}"), json!({"k": "turn", "chat": id, "turn": answer.clone()}))])?;
        }
        self.turns.push(answer);
        Ok(())
    }

    /// /chat's body, as askcat-web sends it (chats.ts): the chat's mode, its menus (apps, skills), its workspace, how it thinks and searches
    pub fn body(&self, run: &str, id: &str, answer_id: &str, answer_at: f64) -> Value {
        let mut body = json!({"run": run, "model": self.model, "messages": self.messages(), "keep": {"chat": id, "turn": {"id": answer_id, "at": answer_at}}});
        if let Some(m) = &self.mode {
            body["mode"] = json!(m); // (none: the account's mode for new chats, as the server has it)
        }
        if let Some(z) = std::env::var("TZ").ok().filter(|z| z.contains('/')) {
            body["tz"] = json!(z);
        }
        for (k, v) in [("apps", &self.apps), ("reads", &self.reads), ("skills", &self.skills)] {
            if !v.is_empty() {
                body[k] = json!(v);
            }
        }
        // (/chat's names for them: each app's level, and the MCP servers on)
        for (k, v) in [("app_levels", &self.levels), ("mcp", &self.mcp)] {
            if !v.is_empty() {
                body[k] = json!(v);
            }
        }
        if self.work {
            body["work"] = json!(true);
        }
        match &self.think {
            Value::Bool(true) => body["think"] = json!("medium"),
            Value::String(s) if !s.is_empty() => body["think"] = json!(s),
            _ => {}
        }
        if let Some(w) = self.web.as_deref().filter(|w| *w == "always" || *w == "off") {
            body["web"] = json!(w);
        }
        body
    }
}

/// One thing the answer did, as a line (the web's steps, the workspace's, what the person was asked)
#[derive(Clone, Debug, PartialEq)]
pub struct Step {
    /// web, run (the workspace), asked
    pub kind: &'static str,
    /// what it was: the search, the page, the command, the tool
    pub what: String,
    /// on (under way), done, failed, or what the person said
    pub state: String,
    /// what came of it, when there's something to open
    pub out: String,
}

fn line_of(s: &str) -> String {
    s.split_whitespace().collect::<Vec<_>>().join(" ")
}

/// The answer's steps so far, from the run's state (or a kept turn): GET /chat/{run}'s web, work and said
pub fn steps_of(r: &Value) -> Vec<Step> {
    let mut out = vec![];
    for s in r.pointer("/web/steps").and_then(Value::as_array).into_iter().flatten() {
        let what = if s["k"] == "search" { format!("search: {}", s["q"].as_str().unwrap_or("")) } else { format!("read {}", s["url"].as_str().unwrap_or("")) };
        out.push(Step { kind: "web", what: line_of(&what), state: s["state"].as_str().unwrap_or("done").to_string(), out: s["title"].as_str().unwrap_or("").to_string() });
    }
    for s in r.pointer("/work/steps").and_then(Value::as_array).into_iter().flatten() {
        let k = s["k"].as_str().unwrap_or("step").replace('_', " ");
        let what = s["what"].as_str().map(line_of).filter(|w| !w.is_empty()).map(|w| format!("{k}: {w}")).unwrap_or(k);
        let mut more = s["out"].as_str().unwrap_or("").to_string();
        if let Some(why) = s["why"].as_str().filter(|w| !w.is_empty()) {
            more = if more.is_empty() { why.to_string() } else { format!("{why}\n{more}") };
        }
        out.push(Step { kind: "run", what, state: s["state"].as_str().unwrap_or("done").to_string(), out: more });
    }
    for s in r["said"].as_array().into_iter().flatten() {
        let what = s["what"].as_str().map(line_of).filter(|w| !w.is_empty()).map(|w| format!("{}: {w}", s["tool"].as_str().unwrap_or("?"))).unwrap_or_else(|| s["tool"].as_str().unwrap_or("?").to_string());
        let said = match s["said"].as_str().unwrap_or("") {
            "once" => "allowed once",
            "chat" => "allowed for this chat",
            "no" => "not allowed",
            "late" => "not answered in time",
            "scope" => "beyond the token",
            "admin" => "kept from you by the admin",
            "off" => "turned off",
            "held" => "held back",
            x => x,
        };
        out.push(Step { kind: "asked", what, state: said.to_string(), out: s["needs"].as_str().map(|n| format!("needs: {n}")).unwrap_or_default() });
    }
    out
}

/// What an answer being written tells as it goes
#[derive(Clone, Debug)]
pub enum Update {
    /// a file being sent first, and sent
    Sending(String),
    Sent,
    /// waiting its turn on the server's GPU (or not any more)
    Waiting(bool),
    /// the chat's older part being summarised first
    Summarising(bool),
    Thought(String),
    Text(String),
    Steps(Vec<Step>),
    /// the person's word asked for (a permission card), or no longer
    Ask(Value),
    AskGone,
    /// {usage, summed, unread}: how much of the context it took, and how much of the chat a summary stood for
    Usage(Value),
    Done { error: Option<String>, stopped: bool },
}

/// Where an answer goes as it's written: the screen, or the plain printing
pub trait Sink {
    /// `run`: the answer's (to answer a card with); empty before it's begun
    fn update(&mut self, api: &Api, run: &str, u: Update);
}

/// The plain one: printed (stdout the answer, stderr the notes), a card asked about on the terminal
#[derive(Default)]
pub struct Plain {
    note: bool,
    steps: usize,
}

impl Plain {
    fn clear(&mut self) {
        if self.note && is_tty() {
            eprint!("\r\x1b[2K");
        }
        self.note = false;
    }
    fn say(&mut self, s: &str) {
        self.clear();
        if is_tty() {
            eprint!("{}", dim(s));
            self.note = true;
        }
    }
}

impl Sink for Plain {
    fn update(&mut self, api: &Api, run: &str, u: Update) {
        match u {
            Update::Sending(f) => self.say(&format!("(sending {f}…)")),
            Update::Sent => self.clear(),
            Update::Waiting(true) => self.say("(waiting its turn…)"),
            Update::Summarising(true) => self.say("(summarising the chat's older part…)"),
            Update::Thought(_) if !self.note => self.say("(thinking…)"),
            Update::Text(piece) => {
                self.clear();
                print!("{piece}");
                let _ = std::io::stdout().flush();
            }
            Update::Steps(all) => {
                for s in all.iter().skip(self.steps).filter(|s| s.state != "on") {
                    self.clear();
                    eprintln!("{}", dim(&format!("· {} ({})", s.what, s.state)));
                }
                self.steps = self.steps.max(all.iter().take_while(|s| s.state != "on").count());
            }
            Update::Ask(card) => {
                self.clear();
                permit(api, run, &card);
            }
            Update::Done { error, stopped } => {
                self.clear();
                if let Some(e) = &error {
                    eprintln!("askcat: {e}");
                } else if stopped {
                    eprintln!("{}", dim("(stopped)"));
                }
            }
            _ => {}
        }
    }
}

/// How long a text is in UTF-16 units (as the server and the web count where an answer is)
fn units(s: &str) -> u64 {
    s.encode_utf16().count() as u64
}

/// What of `piece` (which begins at `from`) is past `have` units
fn past(piece: &str, from: u64, have: u64) -> String {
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

/// The run's answer, told to `sink` as it's written: {content, thought, error?, kept}
fn follow(api: &Api, run: &str, sink: &mut dyn Sink) -> Result<Value, String> {
    let (mut text, mut thought) = (String::new(), String::new());
    let (mut waiting, mut summarising) = (false, false);
    let (mut steps, mut card) = (vec![], String::new());
    STOP.store(false, Ordering::SeqCst);
    WRITING.store(true, Ordering::SeqCst);
    let mut stopped = false;
    let out = loop {
        if STOP.load(Ordering::SeqCst) && !stopped {
            stopped = true;
            let _ = api.post(&format!("/api/askcat/chat/{run}/stop"), &json!({}));
        }
        let (at, tat) = (units(&text), units(&thought));
        let r = match api.get_query(&format!("/api/askcat/chat/{run}"), &[("after", &at.to_string()), ("tafter", &tat.to_string())]) {
            Ok(r) => r,
            Err(e) => break Err(e),
        };
        let t = past(r["thought"].as_str().unwrap_or(""), r["tat"].as_u64().unwrap_or(tat), tat);
        if !t.is_empty() {
            thought.push_str(&t);
            sink.update(api, run, Update::Thought(t));
        }
        let w = !r["waiting"].is_null() && text.is_empty();
        if w != waiting {
            waiting = w;
            sink.update(api, run, Update::Waiting(w));
        }
        let s = r["summarising"].as_bool().unwrap_or(false);
        if s != summarising {
            summarising = s;
            sink.update(api, run, Update::Summarising(s));
        }
        let now = steps_of(&r);
        if now != steps {
            steps = now.clone();
            sink.update(api, run, Update::Steps(now));
        }
        match r.get("ask").filter(|c| c.is_object()) {
            Some(c) if c["id"].as_str().unwrap_or("") != card => {
                card = c["id"].as_str().unwrap_or("").to_string();
                sink.update(api, run, Update::Ask(c.clone()));
            }
            None if !card.is_empty() => {
                card.clear();
                sink.update(api, run, Update::AskGone);
            }
            _ => {}
        }
        let piece = past(r["text"].as_str().unwrap_or(""), r["at"].as_u64().unwrap_or(at), at);
        if !piece.is_empty() {
            text.push_str(&piece);
            sink.update(api, run, Update::Text(piece));
        }
        if r["done"].as_bool().unwrap_or(false) {
            let error = r.pointer("/error/message").and_then(Value::as_str).map(String::from);
            if !text.ends_with('\n') {
                sink.update(api, run, Update::Text("\n".into()));
            }
            sink.update(api, run, Update::Usage(json!({"usage": r["usage"], "summed": r["summed"], "unread": r["unread"]})));
            sink.update(api, run, Update::Done { error: error.clone(), stopped });
            let mut v = json!({"content": text, "thought": thought, "kept": r["kept"].as_bool().unwrap_or(false)});
            if let Some(e) = error {
                v["error"] = json!(e);
            }
            break Ok(v);
        }
        std::thread::sleep(POLL);
    };
    WRITING.store(false, Ordering::SeqCst);
    out
}

/// Dim words, on a terminal that shows colours (none with NO_COLOR, nor into a file)
pub fn dim(s: &str) -> String {
    if colour() { format!("\x1b[2m{s}\x1b[0m") } else { s.to_string() }
}

pub fn bold(s: &str) -> String {
    if colour() { format!("\x1b[1m{s}\x1b[0m") } else { s.to_string() }
}

fn colour() -> bool {
    no_color_unset() && is_tty()
}

/// NO_COLOR (no-color.org) isn't set: colours may be used
pub fn no_color_unset() -> bool {
    std::env::var_os("NO_COLOR").is_none_or(|v| v.is_empty())
}

/// What the person may say to a card: once, for this chat (not for what can't be undone), or no (with why)
pub fn sayable(card: &Value) -> &'static [&'static str] {
    if card["kind"].as_str() == Some("lasting") { &["once", "no"] } else { &["once", "chat", "no"] }
}

/// The person's word on a card, sent: {card, say, words}
pub fn answer_card(api: &Api, run: &str, card: &str, say: &str, words: &str) -> Result<(), String> {
    api.post(&format!("/api/askcat/chat/{run}/answer"), &json!({"card": card, "say": say, "words": words})).map(|_| ())
}

/// What the model would do, asked of the person (askcat's permission modes): once, for this chat, or no
fn permit(api: &Api, run: &str, card: &Value) {
    let lasting = card["kind"].as_str() == Some("lasting");
    eprintln!("\naskcat would {}: {}", card["tool"].as_str().unwrap_or("act"), card["what"].as_str().unwrap_or(""));
    eprint!("{}", if lasting { "Allow? [y]es once / [n]o / [e] no, and say why: " } else { "Allow? [y]es once / [a]lways in this chat / [n]o / [e] no, and say why: " });
    let _ = std::io::stderr().flush();
    let said = crate::api::read_line().unwrap_or_default().trim().to_lowercase();
    let (say, words) = match said.as_str() {
        "y" | "yes" => ("once", String::new()),
        "a" | "always" if !lasting => ("chat", String::new()),
        "e" => {
            eprint!("Why not? ");
            let _ = std::io::stderr().flush();
            ("no", crate::api::read_line().unwrap_or_default())
        }
        _ => ("no", String::new()),
    };
    if let Err(e) = answer_card(api, run, card["id"].as_str().unwrap_or(""), say, words.trim()) {
        eprintln!("askcat: {e}");
    }
}

/// A new chat's first name (askcat's light model names it later, as on the web)
fn title_of(text: &str, files: &[Value]) -> String {
    let line = text.trim().lines().next().unwrap_or("").trim().to_string();
    let line = if line.is_empty() { files.first().and_then(|f| f["name"].as_str()).unwrap_or("New chat").to_string() } else { line };
    if line.chars().count() > 60 {
        format!("{}…", line.chars().take(57).collect::<String>())
    } else {
        line
    }
}

/// An answer's [n] marks to its web pages taken out (they point to nothing for a model asked later)
fn uncited(text: &str) -> String {
    let b = text.as_bytes();
    let mut out = String::with_capacity(text.len());
    let mut i = 0;
    while i < b.len() {
        let start = if b[i] == b' ' && i + 1 < b.len() && b[i + 1] == b'[' { i + 1 } else { i };
        if b[start] == b'[' {
            let digits = b[start + 1..].iter().take_while(|c| c.is_ascii_digit()).count();
            if (1..=3).contains(&digits) && b.get(start + 1 + digits) == Some(&b']') {
                i = start + digits + 2;
                continue;
            }
        }
        let ch = text[i..].chars().next().unwrap();
        out.push(ch);
        i += ch.len_utf8();
    }
    out
}

pub fn is_tty() -> bool {
    use std::io::IsTerminal;
    std::io::stderr().is_terminal()
}

/// The screen can be drawn: stdin and stdout are a terminal (not a pipe, not a file), and the terminal isn't a dumb one
pub fn screen_ok() -> bool {
    use std::io::IsTerminal;
    std::io::stdin().is_terminal() && std::io::stdout().is_terminal() && std::env::var("TERM").map_or(true, |t| t != "dumb")
}

/// A chat's turns, printed (opening one)
pub fn print_turns(turns: &[Value]) {
    for t in turns {
        let who = match t["role"].as_str() {
            Some("user") => "you".to_string(),
            _ => t["model"].as_str().unwrap_or("askcat").to_string(),
        };
        println!("{}", bold(&who));
        if let Some(q) = t["quote"].as_str() {
            for l in q.lines() {
                println!("> {l}");
            }
        }
        println!("{}", t["content"].as_str().unwrap_or(""));
        for f in t["files"].as_array().into_iter().flatten() {
            println!("{}", dim(&format!("[{}]", f["name"].as_str().unwrap_or("file"))));
        }
        if let Some(e) = t["error"].as_str() {
            println!("{}", dim(&format!("(error: {e})")));
        }
        println!();
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn uncited_takes_out_marks() {
        assert_eq!(uncited("Cats sleep [1] a lot [12].[x] [1234]"), "Cats sleep a lot.[x] [1234]");
        assert_eq!(uncited("고양이 [3]는"), "고양이는");
    }
    #[test]
    fn pieces_past_what_is_had() {
        assert_eq!(past("abc", 0, 0), "abc");
        assert_eq!(past("abcdef", 2, 4), "cdef");
        assert_eq!(past("😀x", 0, 2), "x");
        assert_eq!(past("ab", 0, 5), "");
        assert_eq!(units("😀x"), 3);
    }
    #[test]
    fn titles() {
        assert_eq!(title_of("  hello\nworld", &[]), "hello");
        assert_eq!(title_of("", &[json!({"name": "a.pdf"})]), "a.pdf");
        assert_eq!(title_of(&"x".repeat(80), &[]).chars().count(), 58);
    }
}
