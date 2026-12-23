//! The screen's state, and what keys and the server's news do to it. Nothing here waits on the network: what's to be done is given
//! back as an `Action` (mod.rs does it, on a thread of its own, and tells what came of it as a `Msg`), so it's tested without a terminal.

use super::input::{self, Input};
use crate::chat::{sayable, Access, Chat, Step, Update};
use super::select::{self, At, Sel};
use crossterm::event::{KeyCode, KeyEvent, KeyEventKind, KeyModifiers, MouseButton, MouseEvent, MouseEventKind};
use serde_json::{json, Value};
use std::cell::{Cell, RefCell};
use std::collections::HashMap;
use std::path::PathBuf;
use std::time::{Duration, Instant};

/// The chat's commands, with what each takes and does (the /help and the completion list)
pub const COMMANDS: &[(&str, &str, &str)] = &[
    ("/new", "", "a new chat"),
    ("/resume", "", "go on with one of your chats (a picker: type to search)"),
    ("/chats", "[WORDS]", "your chats, searched"),
    ("/model", "[MODEL]", "the model this chat uses"),
    ("/mode", "[ask|read|plan|all]", "how far the model may act by itself in this chat"),
    ("/apps", "", "your other apps' tools and your MCP servers in this chat: off, read only, or all"),
    ("/skills", "", "your skills in this chat"),
    ("/files", "[clear]", "the files attached (and to be sent)"),
    ("/attach", "FILE", "a file sent with the next message (or @FILE in it)"),
    ("/title", "[NEW TITLE]", "the chat's title, or a new one"),
    ("/mouse", "", "the mouse is askcat's: the wheel scrolls, a drag selects and copies (on) / the terminal's own (off)"),
    ("/help", "", "keys and commands"),
    ("/quit", "", "leave (the chat is kept)"),
];

pub const MODES: &[(&str, &str)] = &[
    ("ask", "asks before every tool it uses"),
    ("read", "reads by itself; asks before changing anything"),
    ("plan", "only reads and plans: changes nothing"),
    ("all", "does what it needs; asks only before what can't be undone"),
];

pub const KEYS: &str = "Enter sends · Alt+Enter or Shift+Enter (or Ctrl+J) a new line · ↑/↓ what you sent before · @ a file (Tab completes)
Esc stops an answer · Ctrl+O opens or folds thinking and tool results · PgUp/PgDn (or the mouse wheel) scroll · a drag selects and copies, a double-click a word (Shift-drag: the terminal's own) · Ctrl+C twice leaves";

#[derive(Clone, Debug, Default)]
pub struct Answer {
    pub model: String,
    pub text: String,
    pub thought: String,
    pub steps: Vec<Step>,
    pub error: Option<String>,
    pub stopped: bool,
    pub live: bool,
    pub waiting: bool,
    pub summarising: bool,
    pub sending: Option<String>,
}

#[derive(Clone, Debug)]
pub enum Item {
    User { text: String, files: Vec<String> },
    Answer(Answer),
    Note { text: String, bad: bool },
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Pick {
    Chats,
    Models,
    Modes,
    Apps,
    Skills,
}

#[derive(Clone, Debug, Default)]
pub struct Row {
    pub key: String,
    pub label: String,
    /// beside it, dim: when, the model, how many
    pub detail: String,
    /// under it: the first line, or the words found
    pub sub: String,
    /// an app's access, a skill on or off, the chat's own model
    pub state: String,
    pub disabled: bool,
}

#[derive(Clone, Debug)]
pub struct Picker {
    pub kind: Pick,
    pub title: String,
    pub query: String,
    pub rows: Vec<Row>,
    pub sel: usize,
    pub loading: bool,
    pub more: bool,
    typed: Option<Instant>,
    /// what the listing shown was asked with (Chats: the server searches)
    pub asked: String,
}

impl Picker {
    fn new(kind: Pick, title: &str) -> Picker {
        Picker { kind, title: title.into(), query: String::new(), rows: vec![], sel: 0, loading: true, more: false, typed: None, asked: String::new() }
    }

    /// The rows shown: the server's search (chats), else those whose name has what's typed
    pub fn shown(&self) -> Vec<&Row> {
        let q = self.query.to_lowercase();
        self.rows.iter().filter(|r| self.kind == Pick::Chats || q.is_empty() || r.label.to_lowercase().contains(&q) || r.detail.to_lowercase().contains(&q)).collect()
    }
}

#[derive(Clone, Debug)]
pub struct Card {
    pub run: String,
    pub card: Value,
    /// [e]: the person's words on why not, being written
    pub why: Option<Input>,
}

/// What's to be done outside the screen (mod.rs)
#[derive(Clone, Debug, PartialEq)]
pub enum Action {
    Send { text: String, files: Vec<PathBuf> },
    Stop,
    Answer { run: String, card: String, say: String, words: String },
    Chats(String),
    /// the account's newest chat opened (`askcat -c`)
    Newest,
    Open(String),
    Models,
    Apps,
    Skills,
    /// a change of the chat's record, sent to the server (the chat is there already)
    Save(Value),
    Mouse(bool),
    /// text selected with the mouse, put on the clipboard (OSC 52: select.rs)
    Copy(String),
    Quit,
}

/// What came from outside
#[derive(Debug)]
pub enum Msg {
    Up(String, Update),
    Finished(Box<Chat>, Result<(), String>),
    Chats(String, Result<Value, String>),
    Opened(Result<Box<Chat>, String>),
    Models(Result<Vec<Value>, String>),
    Apps(Result<Vec<Value>, String>),
    Skills(Result<Value, String>),
    /// GET /server: a new chat's mode
    Server(Value),
    Me(String),
    Note(String),
    Failed(String),
}

/// An item's lines as drawn: (its version, the width, whether details were open, the lines)
pub type Drawn = (u64, u16, bool, Vec<ratatui::text::Line<'static>>);

pub struct App {
    pub server: String,
    pub user: String,
    pub chat: Chat,
    pub items: Vec<Item>,
    /// a number for each item that changes when it does (the drawing kept for it is then drawn again)
    pub vers: Vec<u64>,
    ver: u64,
    pub input: Input,
    pub picker: Option<Picker>,
    pub card: Option<Card>,
    pub busy: bool,
    pub files: Vec<PathBuf>,
    pub details: bool,
    pub mouse: bool,
    /// the first line shown (None: the newest, following what's written)
    pub top: Option<usize>,
    /// the transcript's lines and the room for them, as last drawn
    pub total: Cell<usize>,
    pub room: Cell<usize>,
    pub cache: RefCell<HashMap<usize, Drawn>>,
    pub models: Vec<Value>,
    pub apps: Vec<Value>,
    pub skills: Vec<Value>,
    pub new_mode: String,
    pub usage: Option<u64>,
    pub summed: u64,
    pub hint: Option<(String, Instant)>,
    armed: Option<Instant>,
    pub quit: bool,
    pub here: PathBuf,
    /// the completion list's chosen row
    pub pick_sel: usize,
    pub run: String,
    /// text selected with the mouse (select.rs); where the chat was drawn (x, y, width, height), its first line there, and the text of
    /// each line of the transcript, as last drawn
    pub sel: Option<Sel>,
    pub chat_area: Cell<(u16, u16, u16, u16)>,
    pub shown_top: Cell<usize>,
    pub lines: RefCell<Vec<String>>,
    clicked: Option<(Instant, At)>,
    dragging: bool,
}

/// Turns of a chat drawn when it's opened (the newest); the rest said to be there
pub const SHOWN_TURNS: usize = 40;
/// (two presses this close, at the same place: a double-click)
pub const DOUBLE_MS: u64 = 400;
/// (the /apps picker's key of an outside MCP server's row)
pub const MCP_KEY: &str = "mcp:";

impl App {
    pub fn new(server: &str, model: &str) -> App {
        App {
            server: server.to_string(),
            user: String::new(),
            chat: Chat::new(model),
            items: vec![],
            vers: vec![],
            ver: 0,
            input: Input::new(),
            picker: None,
            card: None,
            busy: false,
            files: vec![],
            details: false,
            mouse: true,
            top: None,
            total: Cell::new(0),
            room: Cell::new(0),
            cache: RefCell::new(HashMap::new()),
            models: vec![],
            apps: vec![],
            skills: vec![],
            new_mode: "read".into(),
            usage: None,
            summed: 0,
            hint: None,
            armed: None,
            quit: false,
            here: std::env::current_dir().unwrap_or_default(),
            pick_sel: 0,
            run: String::new(),
            sel: None,
            chat_area: Cell::new((0, 0, 0, 0)),
            shown_top: Cell::new(0),
            lines: RefCell::new(vec![]),
            clicked: None,
            dragging: false,
        }
    }

    // ---------- the mouse: the wheel scrolls; a drag selects, a double-click a word, letting go copies (select.rs) ----------
    /// The transcript's point under a cell of the screen (None: not in the chat)
    fn at(&self, x: u16, y: u16, clamp: bool) -> Option<At> {
        let (cx, cy, w, h) = self.chat_area.get();
        if w == 0 || h == 0 {
            return None;
        }
        if !clamp && (x < cx || x >= cx + w || y < cy || y >= cy + h) {
            return None;
        }
        let row = y.clamp(cy, cy + h - 1) - cy;
        let line = (self.shown_top.get() + row as usize).min(self.total.get().saturating_sub(1));
        Some((line, x.clamp(cx, cx + w - 1).saturating_sub(cx) as usize))
    }

    pub fn mouse(&mut self, m: MouseEvent) -> Vec<Action> {
        if m.modifiers.contains(KeyModifiers::SHIFT) {
            return vec![];  // (the terminal's own selection: most never tell a program of it anyway)
        }
        match m.kind {
            MouseEventKind::ScrollUp => self.scroll(-3),
            MouseEventKind::ScrollDown => self.scroll(3),
            MouseEventKind::Down(MouseButton::Left) => {
                self.dragging = false;
                let Some(at) = self.at(m.column, m.row, false) else {
                    self.sel = None;
                    return vec![];
                };
                let twice = self.clicked.is_some_and(|(t, was)| t.elapsed() < Duration::from_millis(DOUBLE_MS) && was == at);
                self.clicked = Some((Instant::now(), at));
                if twice {
                    let line = self.lines.borrow().get(at.0).cloned().unwrap_or_default();
                    self.clicked = None;
                    if let Some((a, b)) = select::word(&line, at.1) {
                        let s = Sel { from: (at.0, a), to: (at.0, b) };
                        self.sel = Some(s);
                        return self.copied(s);
                    }
                    return vec![];
                }
                self.sel = Some(Sel { from: at, to: at });
                self.dragging = true;
            }
            MouseEventKind::Drag(MouseButton::Left) if self.dragging => {
                let (_, cy, _, h) = self.chat_area.get();
                if m.row < cy {
                    self.scroll(-1);
                } else if m.row >= cy + h {
                    self.scroll(1);
                }
                let at = self.at(m.column, m.row, true);
                if let (Some(s), Some(at)) = (self.sel.as_mut(), at) {
                    s.to = at;
                }
            }
            MouseEventKind::Up(MouseButton::Left) if self.dragging => {
                self.dragging = false;
                match self.sel {
                    Some(s) if !s.is_point() => return self.copied(s),
                    _ => self.sel = None,
                }
            }
            _ => {}
        }
        vec![]
    }

    fn copied(&mut self, s: Sel) -> Vec<Action> {
        let text = select::text(&self.lines.borrow(), &s);
        if text.trim().is_empty() {
            return vec![];
        }
        let n = text.chars().count();
        self.hint(&format!("Copied {n} character{} (Shift-drag: the terminal's own selection).", if n == 1 { "" } else { "s" }));
        vec![Action::Copy(text)]
    }

    // ---------- the transcript ----------
    fn push(&mut self, it: Item) {
        self.items.push(it);
        self.ver += 1;
        self.vers.push(self.ver);
    }

    fn touch(&mut self, i: usize) {
        self.ver += 1;
        if let Some(v) = self.vers.get_mut(i) {
            *v = self.ver;
        }
    }

    pub fn note(&mut self, text: &str) {
        self.push(Item::Note { text: text.to_string(), bad: false });
    }

    pub fn bad(&mut self, text: &str) {
        self.push(Item::Note { text: text.to_string(), bad: true });
    }

    fn reset(&mut self) {
        self.items.clear();
        self.vers.clear();
        self.cache.borrow_mut().clear();
        self.top = None;
        self.usage = None;
        self.summed = 0;
    }

    fn live(&mut self) -> Option<(usize, &mut Answer)> {
        let i = self.items.len().checked_sub(1)?;
        match self.items.get_mut(i) {
            Some(Item::Answer(a)) if a.live => Some((i, a)),
            _ => None,
        }
    }

    /// A chat's turns drawn (the newest SHOWN_TURNS)
    pub fn show_turns(&mut self) {
        let turns = self.chat.turns.clone();
        let skip = turns.len().saturating_sub(SHOWN_TURNS);
        if skip > 0 {
            self.note(&format!("({skip} earlier messages aren't drawn here: they're all on the web)"));
        }
        for t in &turns[skip..] {
            let text = t["content"].as_str().unwrap_or("").to_string();
            let files = t["files"].as_array().map(|a| a.iter().filter_map(|f| f["name"].as_str().map(String::from)).collect()).unwrap_or_default();
            if t["role"] == "user" {
                let text = match t["quote"].as_str() {
                    Some(q) => format!("{}\n{text}", q.lines().map(|l| format!("> {l}")).collect::<Vec<_>>().join("\n")),
                    None => text,
                };
                self.push(Item::User { text, files });
            } else {
                let mut a = Answer { model: t["model"].as_str().unwrap_or("").to_string(), text, thought: t["thought"].as_str().unwrap_or("").to_string(), ..Default::default() };
                a.error = t["error"].as_str().map(String::from);
                a.stopped = t["stopped"].as_bool().unwrap_or(false);
                let sources: Vec<String> = t["sources"].as_array().into_iter().flatten().filter_map(|s| s["url"].as_str().map(String::from)).collect();
                for (n, u) in sources.iter().enumerate() {
                    a.steps.push(Step { kind: "web", what: format!("[{}] {u}", n + 1), state: "source".into(), out: String::new() });
                }
                self.push(Item::Answer(a));
            }
        }
    }

    // ---------- the status line ----------
    pub fn window(&self) -> Option<u64> {
        self.models.iter().find(|m| m["id"] == self.chat.model.as_str()).and_then(|m| m["context_window"].as_u64())
    }

    pub fn mode(&self) -> &str {
        self.chat.mode.as_deref().unwrap_or(&self.new_mode)
    }

    /// The apps on in the chat, as the status line says them ("dbcat", "tabcat (read only)")
    pub fn apps_on(&self) -> Vec<String> {
        let local = self.local();
        let mut out: Vec<String> = self.chat.apps.iter().map(|a| if self.chat.access(a, local) == Access::All { a.clone() } else { format!("{a} (read only)") }).collect();
        out.extend(self.chat.reads.iter().filter(|a| !self.chat.apps.contains(a)).map(|a| format!("{a} (read only)")));
        out.extend(self.chat.mcp.iter().map(|(s, l)| if l == "all" { format!("{s} (MCP)") } else { format!("{s} (MCP, read only)") }));
        out
    }

    /// Whether the chat's model is one of the server's own (/v1/models' `server`): its apps start as Read only, as on the web
    pub fn local(&self) -> bool {
        self.models.iter().find(|m| m["id"] == self.chat.model.as_str()).is_some_and(|m| m["server"].as_bool().unwrap_or(false))
    }

    pub fn hint(&mut self, s: &str) {
        self.hint = Some((s.to_string(), Instant::now()));
    }

    // ---------- the completion list ----------
    /// What the word being written may be completed to: /commands, @files
    pub fn completions(&self) -> Vec<(String, String)> {
        if self.picker.is_some() || self.card.is_some() || self.input.lines.len() > 1 {
            return vec![];
        }
        let (start, word) = self.input.word();
        if start == 0 && word.starts_with('/') && !self.input.lines[0].contains(' ') {
            return COMMANDS.iter().filter(|(c, _, _)| c.starts_with(&word) && *c != word).map(|(c, a, d)| (c.to_string(), format!("{a}  {d}").trim().to_string())).collect();
        }
        if word.starts_with('@') {
            return input::paths(&word, &self.here, 8).into_iter().map(|p| (p, String::new())).collect();
        }
        vec![]
    }

    // ---------- keys ----------
    pub fn paste(&mut self, s: &str) -> Vec<Action> {
        if let Some(p) = self.picker.as_mut() {
            p.query.push_str(s.lines().next().unwrap_or(""));
            p.typed = Some(Instant::now());
            p.sel = 0;
        } else if let Some(Card { why: Some(w), .. }) = self.card.as_mut() {
            w.insert_str(&s.replace('\n', " "));
        } else {
            self.input.paste(s);
        }
        vec![]
    }

    pub fn scroll(&mut self, by: isize) {
        let total = self.total.get();
        let room = self.room.get().max(1);
        let most = total.saturating_sub(room);
        let now = self.top.unwrap_or(most) as isize;
        let to = (now + by).clamp(0, most as isize) as usize;
        self.top = if to >= most { None } else { Some(to) };
    }

    pub fn key(&mut self, k: KeyEvent) -> Vec<Action> {
        if k.kind == KeyEventKind::Release {
            return vec![];
        }
        self.sel = None;  // (a key: what was selected is let go of)
        let ctrl = k.modifiers.contains(KeyModifiers::CONTROL);
        let alt = k.modifiers.contains(KeyModifiers::ALT);
        let shift = k.modifiers.contains(KeyModifiers::SHIFT);
        if ctrl && matches!(k.code, KeyCode::Char('c') | KeyCode::Char('d')) {
            if k.code == KeyCode::Char('d') && !self.input.is_empty() {
                return vec![];
            }
            if self.armed.is_some_and(|t| t.elapsed() < Duration::from_secs(2)) {
                self.quit = true;
                return vec![Action::Quit];
            }
            self.armed = Some(Instant::now());
            self.hint("Ctrl-C again to leave");
            if self.picker.take().is_some() {
                return vec![];
            }
            if self.busy {
                return vec![Action::Stop];
            }
            self.input.clear();
            return vec![];
        }
        match k.code {
            KeyCode::PageUp => {
                self.scroll(-(self.room.get().saturating_sub(2).max(1) as isize));
                return vec![];
            }
            KeyCode::PageDown => {
                self.scroll(self.room.get().saturating_sub(2).max(1) as isize);
                return vec![];
            }
            KeyCode::Char('o') if ctrl => {
                self.details = !self.details;
                self.cache.borrow_mut().clear();
                return vec![];
            }
            _ => {}
        }
        if self.picker.is_some() {
            return self.picker_key(k);
        }
        if self.card.is_some() {
            return self.card_key(k);
        }
        let done = self.completions();
        if !done.is_empty() {
            let n = done.len();
            match k.code {
                KeyCode::Up => {
                    self.pick_sel = (self.pick_sel + n - 1) % n;
                    return vec![];
                }
                KeyCode::Down => {
                    self.pick_sel = (self.pick_sel + 1) % n;
                    return vec![];
                }
                KeyCode::Tab | KeyCode::Enter => {
                    let (w, _) = &done[self.pick_sel.min(n - 1)];
                    self.pick_sel = 0;
                    if w.starts_with('/') {
                        let takes = COMMANDS.iter().find(|(c, _, _)| c == w).is_some_and(|(_, a, _)| !a.is_empty());
                        self.input.set(&format!("{w}{}", if takes { " " } else { "" }));
                        if k.code == KeyCode::Enter && !takes {
                            return self.submit();
                        }
                    } else {
                        self.input.replace_word(w);
                    }
                    return vec![];
                }
                _ => {}
            }
        }
        match k.code {
            KeyCode::Esc => {
                if self.busy {
                    return vec![Action::Stop];
                }
            }
            KeyCode::Enter if alt || shift => self.input.newline(),
            KeyCode::Char('j') if ctrl => self.input.newline(),
            KeyCode::Enter => return self.submit(),
            KeyCode::Backspace if alt || ctrl => self.input.delete_word(),
            KeyCode::Backspace => self.input.backspace(),
            KeyCode::Delete => self.input.delete(),
            KeyCode::Left => self.input.left(),
            KeyCode::Right => self.input.right(),
            KeyCode::Home => self.input.home(),
            KeyCode::End => self.input.end(),
            KeyCode::Up if shift => self.scroll(-1),
            KeyCode::Down if shift => self.scroll(1),
            KeyCode::Up => self.input.up(),
            KeyCode::Down => self.input.down(),
            KeyCode::Tab => {}
            KeyCode::Char('a') if ctrl => self.input.home(),
            KeyCode::Char('e') if ctrl => self.input.end(),
            KeyCode::Char('u') if ctrl => self.input.delete_to_start(),
            KeyCode::Char('w') if ctrl => self.input.delete_word(),
            KeyCode::Char('l') if ctrl => self.cache.borrow_mut().clear(),
            KeyCode::Char(c) if !ctrl => {
                self.input.insert(c);
                self.pick_sel = 0;
            }
            _ => {}
        }
        vec![]
    }

    fn card_key(&mut self, k: KeyEvent) -> Vec<Action> {
        let c = self.card.as_mut().unwrap();
        if let Some(w) = c.why.as_mut() {
            match k.code {
                KeyCode::Esc => c.why = None,
                KeyCode::Enter => {
                    let words = w.text().trim().to_string();
                    return self.say("no", &words);
                }
                KeyCode::Backspace => w.backspace(),
                KeyCode::Left => w.left(),
                KeyCode::Right => w.right(),
                KeyCode::Char(ch) => w.insert(ch),
                _ => {}
            }
            return vec![];
        }
        let can = sayable(&c.card);
        match k.code {
            KeyCode::Char('y') | KeyCode::Char('Y') => self.say("once", ""),
            KeyCode::Char('a') | KeyCode::Char('A') if can.contains(&"chat") => self.say("chat", ""),
            KeyCode::Char('n') | KeyCode::Char('N') => self.say("no", ""),
            KeyCode::Char('e') | KeyCode::Char('E') => {
                c.why = Some(Input::new());
                vec![]
            }
            KeyCode::Esc if self.busy => vec![Action::Stop],
            _ => vec![],
        }
    }

    fn say(&mut self, say: &str, words: &str) -> Vec<Action> {
        let Some(c) = self.card.take() else { return vec![] };
        vec![Action::Answer { run: c.run, card: c.card["id"].as_str().unwrap_or("").to_string(), say: say.into(), words: words.into() }]
    }

    fn picker_key(&mut self, k: KeyEvent) -> Vec<Action> {
        let p = self.picker.as_mut().unwrap();
        let n = p.shown().len();
        match k.code {
            KeyCode::Esc => {
                let kind = p.kind;
                self.picker = None;
                if matches!(kind, Pick::Apps | Pick::Skills) {
                    return self.save_menus(kind);
                }
            }
            KeyCode::Up if n > 0 => p.sel = (p.sel + n - 1) % n,
            KeyCode::Down if n > 0 => p.sel = (p.sel + 1) % n,
            KeyCode::Char(' ') | KeyCode::Left | KeyCode::Right if matches!(p.kind, Pick::Apps | Pick::Skills) => {
                let back = k.code == KeyCode::Left;
                if let Some(key) = p.shown().get(p.sel).filter(|r| !r.disabled).map(|r| r.key.clone()) {
                    self.toggle(&key, back);
                }
            }
            KeyCode::Enter => {
                let Some(row) = p.shown().get(p.sel).map(|r| (*r).clone()) else { return vec![] };
                let kind = p.kind;
                if matches!(kind, Pick::Apps | Pick::Skills) {
                    self.picker = None;
                    return self.save_menus(kind);
                }
                self.picker = None;
                return self.chosen(kind, &row.key);
            }
            KeyCode::Backspace => {
                p.query.pop();
                p.typed = Some(Instant::now());
                p.sel = 0;
            }
            KeyCode::Char(c) if !k.modifiers.contains(KeyModifiers::CONTROL) && !(c == ' ' && p.query.is_empty()) => {
                p.query.push(c);
                p.typed = Some(Instant::now());
                p.sel = 0;
            }
            _ => {}
        }
        vec![]
    }

    /// An app's access, or a skill, changed in its picker (Space, ←/→)
    fn toggle(&mut self, key: &str, back: bool) {
        let p = self.picker.as_ref().unwrap();
        match p.kind {
            Pick::Apps => {
                let local = self.local();
                if let Some(server) = key.strip_prefix(MCP_KEY) {
                    let now = self.chat.mcp_access(server);
                    self.chat.set_mcp_access(server, if back { now.next().next() } else { now.next() });
                } else {
                    let now = self.chat.access(key, local);
                    self.chat.set_access(key, if back { now.next().next() } else { now.next() });
                }
            }
            Pick::Skills => {
                if key == "*" {
                    self.chat.skills = if self.chat.skills == ["*"] { vec![] } else { vec!["*".into()] };
                } else {
                    let mut on: Vec<String> = if self.chat.skills == ["*"] { self.skills.iter().filter_map(|s| s["name"].as_str().map(String::from)).collect() } else { self.chat.skills.clone() };
                    if on.iter().any(|s| s == key) {
                        on.retain(|s| s != key);
                    } else {
                        on.push(key.to_string());
                        on.sort();
                    }
                    self.chat.skills = on;
                }
            }
            _ => {}
        }
        self.fill_menu();
    }

    /// The apps' or skills' picker's rows, as the chat has them now
    fn fill_menu(&mut self) {
        let Some(kind) = self.picker.as_ref().map(|p| p.kind) else { return };
        let rows: Vec<Row> = match kind {
            Pick::Apps => self
                .apps
                .iter()
                .map(|a| {
                    let name = a["name"].as_str().unwrap_or("").to_string();
                    if a["mcp"].as_bool().unwrap_or(false) {
                        // (an outside MCP server of the account's: its key, if it needs one, given to this token or not)
                        let locked = a["needs_key"].as_bool().unwrap_or(false) && !a["key_here"].as_bool().unwrap_or(false);
                        let n = a["tools"].as_array().map(|t| t.len()).unwrap_or(0);
                        return Row {
                            key: format!("{MCP_KEY}{name}"),
                            label: format!("{name} (MCP)"),
                            detail: if locked { "its key isn't given to this token: make a new one in askcat's Settings, or askcat login again".into() } else { format!("{n} tools · {}", a["host"].as_str().unwrap_or("")) },
                            state: if locked { "—".into() } else { self.chat.mcp_access(&name).label().into() },
                            disabled: locked,
                            ..Default::default()
                        };
                    }
                    let admin = a["admin"].as_bool().unwrap_or(false);
                    let n = a["tools"].as_u64().or_else(|| a["tools"].as_array().map(|t| t.len() as u64)).unwrap_or(0);
                    let what = if a["changes"].as_u64().unwrap_or(0) > 0 || a["changes"].as_bool().unwrap_or(false) { "reads and changes" } else { "only reads" };
                    Row {
                        key: name.clone(),
                        label: name.clone(),
                        detail: if admin { "kept from you by the admin".into() } else { format!("{n} tools · {what}") },
                        state: if admin { "—".into() } else { self.chat.access(&name, self.local()).label().into() },
                        disabled: admin,
                        ..Default::default()
                    }
                })
                .collect(),
            Pick::Skills => {
                let all = self.chat.skills == ["*"];
                let mut rows = vec![Row { key: "*".into(), label: "all of them".into(), detail: "every skill you have, also those made later".into(), state: if all { "on".into() } else { "off".into() }, ..Default::default() }];
                rows.extend(self.skills.iter().map(|s| {
                    let name = s["name"].as_str().unwrap_or("").to_string();
                    let on = all || self.chat.skills.contains(&name);
                    Row { key: name.clone(), label: name, detail: s["description"].as_str().unwrap_or("").to_string(), state: if on { "on".into() } else { "off".into() }, ..Default::default() }
                }));
                rows
            }
            _ => return,
        };
        let p = self.picker.as_mut().unwrap();
        p.rows = rows;
        p.loading = false;
    }

    /// The menus' change kept: sent now (the chat is there), or with the chat's first message
    fn save_menus(&mut self, kind: Pick) -> Vec<Action> {
        let what = match kind {
            Pick::Apps => {
                let on = self.apps_on();
                if on.is_empty() { "No apps' tools in this chat.".to_string() } else { format!("Apps in this chat: {}.", on.join(", ")) }
            }
            _ => {
                if self.chat.skills.is_empty() { "No skills in this chat.".to_string() } else if self.chat.skills == ["*"] { "All your skills in this chat.".to_string() } else { format!("Skills in this chat: {}.", self.chat.skills.join(", ")) }
            }
        };
        self.hint(&what);
        if self.chat.id.is_some() {
            vec![Action::Save(self.chat.change(self.chat.menus()))]
        } else {
            vec![]
        }
    }

    fn chosen(&mut self, kind: Pick, key: &str) -> Vec<Action> {
        match kind {
            Pick::Chats => vec![Action::Open(key.to_string())],
            Pick::Models => self.set_model(key),
            Pick::Modes => self.set_mode(key),
            _ => vec![],
        }
    }

    fn set_model(&mut self, id: &str) -> Vec<Action> {
        if !self.models.is_empty() && !self.models.iter().any(|m| m["id"] == id) {
            self.bad(&format!("{id}: not among your models (/model lists them)"));
            return vec![];
        }
        self.chat.model = id.to_string();
        self.hint(&format!("This chat now uses {id}."));
        vec![]
    }

    fn set_mode(&mut self, m: &str) -> Vec<Action> {
        if !MODES.iter().any(|(x, _)| *x == m) {
            self.bad(&format!("{m}: a mode is ask, read, plan or all"));
            return vec![];
        }
        self.chat.mode = Some(m.to_string());
        self.hint(&format!("Mode: {m} ({}).", MODES.iter().find(|(x, _)| *x == m).unwrap().1));
        if self.chat.id.is_some() {
            return vec![Action::Save(self.chat.change(json!({"mode": m})))];
        }
        vec![]
    }

    fn open_picker(&mut self, kind: Pick, title: &str, query: &str) {
        let mut p = Picker::new(kind, title);
        p.query = query.to_string();
        p.asked = query.to_string();
        self.picker = Some(p);
    }

    /// The picker of chats (`askcat -r`, /resume, /chats)
    pub fn resume(&mut self, query: &str) -> Vec<Action> {
        self.open_picker(Pick::Chats, "Resume a chat", query);
        vec![Action::Chats(query.to_string())]
    }

    /// Time passing: what's typed in the chats' picker searched once typing pauses; a hint goes after a while
    pub fn tick(&mut self) -> Vec<Action> {
        if self.hint.as_ref().is_some_and(|(_, t)| t.elapsed() > Duration::from_secs(4)) {
            self.hint = None;
        }
        if let Some(p) = self.picker.as_mut() {
            if p.kind == Pick::Chats && p.typed.is_some_and(|t| t.elapsed() > Duration::from_millis(250)) {
                p.typed = None;
                if p.query != p.asked {
                    p.asked = p.query.clone();
                    p.loading = true;
                    return vec![Action::Chats(p.query.clone())];
                }
            }
        }
        vec![]
    }

    fn submit(&mut self) -> Vec<Action> {
        let raw = self.input.expanded();
        let t = raw.trim().to_string();
        if t.is_empty() {
            return vec![];
        }
        if let Some(c) = t.strip_prefix('/').filter(|c| !c.starts_with('/') && !c.contains('\n')) {
            let (name, arg) = c.split_once(' ').map(|(a, b)| (a, b.trim())).unwrap_or((c, ""));
            if COMMANDS.iter().any(|(x, _, _)| &x[1..] == name) || ["exit", "q", "open", "a"].contains(&name) {
                self.input.remember(&raw);
                self.input.clear();
                return self.command(name, arg);
            }
            self.bad(&format!("/{name}: not known (/help lists the commands; //… sends a line that begins with /)"));
            return vec![];
        }
        if self.busy {
            self.hint("An answer is being written: wait for it, or Esc stops it");
            return vec![];
        }
        let t = t.strip_prefix('/').map(String::from).filter(|_| t.starts_with("//")).unwrap_or(t);
        let (text, mut files) = input::take_files(&t, &self.here);
        files.splice(0..0, self.files.drain(..));
        if text.is_empty() && files.is_empty() {
            return vec![];
        }
        self.input.remember(&raw);
        self.input.clear();
        self.top = None;
        let names = files.iter().map(|f| f.file_name().map(|x| x.to_string_lossy().into_owned()).unwrap_or_default()).collect();
        self.push(Item::User { text: text.clone(), files: names });
        self.push(Item::Answer(Answer { model: self.chat.model.clone(), live: true, ..Default::default() }));
        self.busy = true;
        if self.chat.id.is_none() && self.chat.mode.is_none() {
            self.chat.mode = Some(self.new_mode.clone()); // (as the web starts a chat: the account's mode for new chats)
        }
        vec![Action::Send { text, files }]
    }

    fn command(&mut self, name: &str, arg: &str) -> Vec<Action> {
        let busy_says = |s: &mut App| {
            s.hint("Not while an answer is being written (Esc stops it)");
            vec![]
        };
        match name {
            "quit" | "exit" | "q" => {
                self.quit = true;
                vec![Action::Quit]
            }
            "help" => {
                let mut s = String::from("Commands:\n");
                for (c, a, d) in COMMANDS {
                    s.push_str(&format!("  {c} {a}  — {d}\n"));
                }
                s.push_str(&format!("\nKeys:\n{KEYS}"));
                self.note(&s);
                vec![]
            }
            _ if self.busy && !matches!(name, "files" | "mouse") => busy_says(self),
            "new" => {
                self.chat = Chat::new(&self.chat.model.clone());
                self.files.clear();
                self.reset();
                self.note("A new chat.");
                vec![]
            }
            "resume" => self.resume(""),
            "chats" => self.resume(arg),
            "open" if !arg.is_empty() => vec![Action::Open(arg.to_string())],
            "open" => self.resume(""),
            "model" if !arg.is_empty() => self.set_model(arg),
            "model" => {
                self.open_picker(Pick::Models, "The model", "");
                if self.models.is_empty() {
                    return vec![Action::Models];
                }
                self.fill_models();
                vec![]
            }
            "mode" if !arg.is_empty() => self.set_mode(arg),
            "mode" => {
                self.open_picker(Pick::Modes, "How far the model may act by itself in this chat", "");
                let now = self.mode().to_string();
                let p = self.picker.as_mut().unwrap();
                p.rows = MODES.iter().map(|(m, d)| Row { key: m.to_string(), label: m.to_string(), detail: d.to_string(), state: if *m == now { "●".into() } else { String::new() }, ..Default::default() }).collect();
                p.sel = MODES.iter().position(|(m, _)| *m == now).unwrap_or(0);
                p.loading = false;
                vec![]
            }
            "apps" => {
                self.open_picker(Pick::Apps, "Apps in this chat (Space: off → read only → all; Enter keeps)", "");
                vec![Action::Apps]
            }
            "skills" => {
                self.open_picker(Pick::Skills, "Skills in this chat (Space turns one on or off; Enter keeps)", "");
                vec![Action::Skills]
            }
            "files" if arg == "clear" => {
                self.files.clear();
                self.hint("No files to be sent.");
                vec![]
            }
            "files" => {
                let mut s = String::new();
                if !self.files.is_empty() {
                    s.push_str("To be sent with your next message:\n");
                    for f in &self.files {
                        s.push_str(&format!("  {}\n", f.display()));
                    }
                }
                let kept: Vec<String> = self.chat.turns.iter().flat_map(|t| t["files"].as_array().cloned().unwrap_or_default()).filter_map(|f| f["name"].as_str().map(String::from)).collect();
                if !kept.is_empty() {
                    s.push_str("Attached in this chat:\n");
                    for f in kept {
                        s.push_str(&format!("  {f}\n"));
                    }
                }
                self.note(if s.is_empty() { "No files: attach one with @FILE in a message, or /attach FILE." } else { s.trim_end() });
                vec![]
            }
            "attach" | "a" => {
                let p = if let Some(r) = arg.strip_prefix("~/") { std::env::var_os("HOME").map(PathBuf::from).unwrap_or_default().join(r) } else { self.here.join(arg) };
                if p.is_file() {
                    self.hint(&format!("{} goes with your next message.", p.display()));
                    self.files.push(p);
                } else {
                    self.bad(&format!("{arg}: no such file"));
                }
                vec![]
            }
            "title" if arg.is_empty() => {
                let t = if self.chat.title.is_empty() { "(a new chat: it's named by its first message)".to_string() } else { self.chat.title.clone() };
                self.note(&t);
                vec![]
            }
            "title" => {
                self.chat.title = arg.chars().take(120).collect();
                self.hint("Renamed.");
                if self.chat.id.is_some() {
                    return vec![Action::Save(self.chat.change(json!({"named": true})))];
                }
                vec![]
            }
            "mouse" => {
                self.mouse = !self.mouse;
                self.sel = None;
                self.hint(if self.mouse { "The mouse is askcat's: the wheel scrolls, a drag selects and copies (Shift-drag: the terminal's own)." } else { "The mouse is the terminal's: select text, PgUp/PgDn scroll." });
                vec![Action::Mouse(self.mouse)]
            }
            _ => vec![],
        }
    }

    fn fill_models(&mut self) {
        let now = self.chat.model.clone();
        let rows: Vec<Row> = self
            .models
            .iter()
            .filter_map(|m| {
                let id = m["id"].as_str()?.to_string();
                let w = m["context_window"].as_u64().map(|w| format!("{}k context", w / 1000)).unwrap_or_default();
                Some(Row { key: id.clone(), label: id.clone(), detail: w, state: if id == now { "●".into() } else { String::new() }, ..Default::default() })
            })
            .collect();
        if let Some(p) = self.picker.as_mut().filter(|p| p.kind == Pick::Models) {
            p.sel = rows.iter().position(|r| r.key == now).unwrap_or(0);
            p.rows = rows;
            p.loading = false;
        }
    }

    // ---------- what comes from outside ----------
    pub fn on(&mut self, m: Msg) -> Vec<Action> {
        match m {
            Msg::Up(run, u) => return self.update(run, u),
            Msg::Finished(chat, r) => {
                self.busy = false;
                self.card = None;
                if let Some((i, a)) = self.live() {
                    a.live = false;
                    a.waiting = false;
                    a.summarising = false;
                    a.sending = None;
                    if let Err(e) = &r {
                        if a.error.is_none() {
                            a.error = Some(e.clone());
                        }
                    }
                    self.touch(i);
                }
                // (what was sent stays: the server has the chat, the files are the person's to send again)
                self.chat = *chat;
            }
            Msg::Chats(q, got) => {
                let Some(p) = self.picker.as_mut().filter(|p| p.kind == Pick::Chats) else { return vec![] };
                if q != p.asked {
                    return vec![];
                }
                p.loading = false;
                match got {
                    Ok(v) => {
                        p.more = v["more"].as_bool().unwrap_or(false);
                        p.rows = v["chats"].as_array().into_iter().flatten().map(chat_row).collect();
                        p.sel = 0;
                    }
                    Err(e) => {
                        self.picker = None;
                        self.bad(&e);
                    }
                }
            }
            Msg::Opened(Ok(chat)) => {
                if self.busy {
                    return vec![];
                }
                self.chat = *chat;
                self.files.clear();
                self.reset();
                let t = if self.chat.title.is_empty() { "(untitled)".to_string() } else { self.chat.title.clone() };
                self.note(&format!("{t} · {} messages", self.chat.turns.len()));
                self.show_turns();
            }
            Msg::Opened(Err(e)) => self.bad(&e),
            Msg::Models(Ok(ms)) => {
                self.models = ms;
                self.fill_models();
            }
            Msg::Models(Err(e)) | Msg::Apps(Err(e)) | Msg::Skills(Err(e)) | Msg::Failed(e) => {
                if self.picker.as_ref().is_some_and(|p| p.loading) {
                    self.picker = None;
                }
                self.bad(&e);
            }
            Msg::Apps(Ok(a)) => {
                self.apps = a;
                if self.apps.is_empty() {
                    self.picker = None;
                    self.note("No other app on your server has tools for chats.");
                } else {
                    self.fill_menu();
                }
            }
            Msg::Skills(Ok(v)) => {
                self.skills = v["skills"].as_array().cloned().unwrap_or_default();
                if self.skills.is_empty() {
                    self.picker = None;
                    self.note("You have no skills yet: make or import one in askcat's Settings → Skills.");
                } else {
                    self.fill_menu();
                }
            }
            Msg::Server(v) => {
                if let Some(m) = v["mode"].as_str() {
                    self.new_mode = m.to_string();
                }
            }
            Msg::Me(u) => self.user = u,
            Msg::Note(s) => self.hint(&s),
        }
        vec![]
    }

    fn update(&mut self, run: String, u: Update) -> Vec<Action> {
        if !run.is_empty() {
            self.run = run.clone();
        }
        match u {
            Update::Ask(card) => {
                self.card = Some(Card { run, card, why: None });
                return vec![];
            }
            Update::AskGone => {
                self.card = None;
                return vec![];
            }
            Update::Usage(v) => {
                self.usage = v.pointer("/usage/prompt_tokens").and_then(Value::as_u64).or_else(|| v.pointer("/usage/input_tokens").and_then(Value::as_u64)).or(self.usage);
                self.summed = v["summed"].as_u64().unwrap_or(0);
                return vec![];
            }
            _ => {}
        }
        let Some((i, a)) = self.live() else { return vec![] };
        match u {
            Update::Sending(f) => a.sending = Some(f),
            Update::Sent => a.sending = None,
            Update::Waiting(w) => a.waiting = w,
            Update::Summarising(s) => a.summarising = s,
            Update::Thought(t) => a.thought.push_str(&t),
            Update::Text(t) => {
                a.waiting = false;
                a.text.push_str(&t)
            }
            Update::Steps(s) => a.steps = s,
            Update::Done { error, stopped } => {
                a.error = error;
                a.stopped = stopped;
            }
            _ => {}
        }
        self.touch(i);
        vec![]
    }
}

/// When, as a person says it: a moment ago, minutes, hours, days, else the day
pub fn ago(ms: f64, now: f64) -> String {
    let s = ((now - ms) / 1000.0).max(0.0) as u64;
    match s {
        0..=59 => "just now".into(),
        60..=3599 => format!("{}m ago", s / 60),
        3600..=86_399 => format!("{}h ago", s / 3600),
        86_400..=604_799 => format!("{}d ago", s / 86_400),
        _ => crate::day(ms),
    }
}

fn chat_row(c: &Value) -> Row {
    let title = c["title"].as_str().filter(|t| !t.is_empty()).unwrap_or("(untitled)").to_string();
    let turns = c["turns"].as_u64().unwrap_or(0);
    let model = c["model"].as_str().unwrap_or("");
    let sub = c["snippet"].as_str().filter(|s| !s.is_empty()).or(c["first"].as_str()).unwrap_or("").to_string();
    Row {
        key: c["id"].as_str().unwrap_or("").to_string(),
        label: title,
        detail: format!("{} · {model} · {turns} messages", ago(c["at"].as_f64().unwrap_or(0.0), crate::api::now_ms())),
        sub,
        ..Default::default()
    }
}

