//! The full screen of `askcat` (and `askcat chat`, `open`, `-c`, `-r`) on a terminal: ratatui over crossterm, in the terminal's
//! alternate screen (what was there before comes back after). The network is never waited on here: each thing to fetch or send runs on a
//! thread of its own and tells the screen (app.rs) what came of it.

pub mod app;
pub mod input;
pub mod md;
pub mod select;
pub mod view;

use crate::api::{random_id, Api};
use crate::chat::{self, Chat, Sink, Update};
use app::{Action, App, Msg};
use crossterm::event::{self, DisableBracketedPaste, DisableMouseCapture, EnableBracketedPaste, EnableMouseCapture, Event, KeyboardEnhancementFlags, MouseEventKind, PopKeyboardEnhancementFlags, PushKeyboardEnhancementFlags};
use crossterm::terminal::{disable_raw_mode, enable_raw_mode, EnterAlternateScreen, LeaveAlternateScreen};
use crossterm::execute;
use ratatui::backend::CrosstermBackend;
use ratatui::Terminal;
use std::path::PathBuf;
use std::sync::atomic::Ordering;
use std::sync::mpsc::{channel, Sender};
use std::sync::Arc;
use std::time::{Duration, Instant};

/// How the screen begins
#[derive(Clone, Debug, PartialEq)]
pub enum Start {
    New,
    /// the account's newest chat (`askcat -c`)
    Continue,
    /// the picker of chats (`askcat -r`)
    Resume,
    Open(String),
}

/// The answer's news, sent to the screen
struct ToScreen(Sender<Msg>);

impl Sink for ToScreen {
    fn update(&mut self, _api: &Api, run: &str, u: Update) {
        let _ = self.0.send(Msg::Up(run.to_string(), u));
    }
}

fn spawn(tx: &Sender<Msg>, f: impl FnOnce() -> Msg + Send + 'static) {
    let tx = tx.clone();
    std::thread::spawn(move || {
        let _ = tx.send(f());
    });
}

/// What an Action asks, done (on threads: what comes of it goes back as a Msg)
fn act(a: Action, app: &App, api: &Arc<Api>, tx: &Sender<Msg>) {
    let api = api.clone();
    match a {
        Action::Send { text, files } => {
            let mut chat = app.chat.clone();
            let tx2 = tx.clone();
            spawn(tx, move || {
                let mut sink = ToScreen(tx2);
                let r = chat.send_to(&api, &text, &files, &mut sink);
                Msg::Finished(Box::new(chat), r)
            });
        }
        Action::Stop => chat::STOP.store(true, Ordering::SeqCst),
        Action::Answer { run, card, say, words } => spawn(tx, move || match chat::answer_card(&api, &run, &card, &say, &words) {
            Ok(()) => Msg::Note(format!("Said: {}", match say.as_str() { "once" => "yes, once", "chat" => "yes, for this chat", _ => "no" })),
            Err(e) => Msg::Failed(e),
        }),
        Action::Chats(q) => spawn(tx, move || {
            let got = api.chats(&q, 50);
            Msg::Chats(q, got)
        }),
        Action::Newest => spawn(tx, move || match api.chats("", 1) {
            Ok(v) => match v["chats"][0]["id"].as_str() {
                Some(id) => Msg::Opened(Chat::open(&api, id).map(Box::new)),
                None => Msg::Note("No chats yet: this is a new one.".into()),
            },
            Err(e) => Msg::Failed(e),
        }),
        Action::Open(id) => spawn(tx, move || Msg::Opened(Chat::open(&api, &id).map(Box::new))),
        Action::Models => spawn(tx, move || Msg::Models(api.models())),
        Action::Apps => spawn(tx, move || {
            Msg::Apps(api.get("/api/askcat/apps").map(|v| {
                let mut all = v["apps"].as_array().cloned().unwrap_or_default();
                // (the account's outside MCP servers after the apps; none where the admin turned them off, or on an older server)
                if let Ok(m) = api.get("/api/askcat/mcp") {
                    all.extend(m["servers"].as_array().into_iter().flatten().map(|s| {
                        let mut s = s.clone();
                        s["mcp"] = serde_json::json!(true);
                        s
                    }));
                }
                all
            }))
        }),
        Action::Skills => spawn(tx, move || {
            Msg::Skills(api.get("/api/askcat/skills/names").map_err(|e| if e.contains(" 404") { "this server doesn't list skills to the terminal app yet (it's older than this askcat)".into() } else { e }))
        }),
        Action::Save(change) => spawn(tx, move || match api.changes(vec![(random_id(), change)]) {
            Ok(_) => Msg::Note("Kept.".into()),
            Err(e) => Msg::Failed(e),
        }),
        Action::Mouse(on) => {
            let _ = if on { execute!(std::io::stdout(), EnableMouseCapture) } else { execute!(std::io::stdout(), DisableMouseCapture) };
        }
        Action::Copy(text) => {
            // (the terminal's clipboard, by OSC 52: over SSH too; in tmux with set-clipboard on)
            let mut out = std::io::stdout();
            let _ = std::io::Write::write_all(&mut out, select::osc52(&text).as_bytes());
            let _ = std::io::Write::flush(&mut out);
        }
        Action::Quit => {}
    }
}

/// The terminal as it was: raw mode off, the alternate screen left, the mouse and the keyboard's extra codes given back
fn restore(enhanced: bool) {
    let mut out = std::io::stdout();
    if enhanced {
        let _ = execute!(out, PopKeyboardEnhancementFlags);
    }
    let _ = execute!(out, DisableMouseCapture, DisableBracketedPaste, LeaveAlternateScreen, crossterm::cursor::Show);
    let _ = disable_raw_mode();
}

pub fn run(api: Api, server: &str, model: &str, start: Start, files: Vec<PathBuf>) -> Result<(), String> {
    let api = Arc::new(api);
    let (tx, rx) = channel::<Msg>();
    let mut app = App::new(server, model);
    app.files = files;
    let th = md::Theme::from_env();

    enable_raw_mode().map_err(|e| format!("the terminal: {e}"))?;
    let mut out = std::io::stdout();
    if let Err(e) = execute!(out, EnterAlternateScreen, EnableBracketedPaste, EnableMouseCapture) {
        restore(false);
        return Err(format!("the terminal: {e}"));
    }
    // (Shift+Enter told apart from Enter, where the terminal can: kitty's keyboard protocol. Elsewhere Alt+Enter, or Ctrl+J)
    let enhanced = crossterm::terminal::supports_keyboard_enhancement().unwrap_or(false)
        && execute!(out, PushKeyboardEnhancementFlags(KeyboardEnhancementFlags::DISAMBIGUATE_ESCAPE_CODES)).is_ok();
    let hook = std::panic::take_hook();
    std::panic::set_hook(Box::new(move |p| {
        restore(enhanced);
        hook(p);
    }));
    let mut term = match Terminal::new(CrosstermBackend::new(std::io::stdout())) {
        Ok(t) => t,
        Err(e) => {
            restore(enhanced);
            return Err(format!("the terminal: {e}"));
        }
    };

    {
        let a = api.clone();
        spawn(&tx, move || Msg::Me(a.me().ok().and_then(|m| m["username"].as_str().map(String::from)).unwrap_or_default()));
        let a = api.clone();
        spawn(&tx, move || a.get("/api/askcat/server").map(Msg::Server).unwrap_or(Msg::Server(serde_json::Value::Null)));
    }
    let mut todo: Vec<Action> = vec![Action::Models];
    match start {
        Start::New => app.note("A new chat · /help for keys and commands · /resume goes on with another"),
        Start::Continue => todo.push(Action::Newest),
        Start::Resume => todo.extend(app.resume("")),
        Start::Open(id) => todo.push(Action::Open(id)),
    }
    let mut drawn = Instant::now() - Duration::from_secs(1);
    let mut dirty = true;
    let result = loop {
        for a in todo.drain(..) {
            act(a, &app, &api, &tx);
        }
        let moving = app.busy || app.picker.as_ref().is_some_and(|p| p.loading);
        if (dirty || moving) && drawn.elapsed() >= Duration::from_millis(if dirty { 16 } else { 150 }) {
            if let Err(e) = term.draw(|f| view::draw(f, &app, &th)) {
                break Err(format!("the terminal: {e}"));
            }
            drawn = Instant::now();
            dirty = false;
        }
        while let Ok(m) = rx.try_recv() {
            todo.extend(app.on(m));
            dirty = true;
        }
        match event::poll(Duration::from_millis(30)) {
            Ok(true) => {
                match event::read() {
                    Ok(Event::Key(k)) => todo.extend(app.key(k)),
                    Ok(Event::Paste(s)) => todo.extend(app.paste(&s)),
                    Ok(Event::Mouse(m)) => {
                        if matches!(m.kind, MouseEventKind::Moved) {
                            continue;
                        }
                        todo.extend(app.mouse(m))
                    }
                    Ok(Event::Resize(..)) => app.cache.borrow_mut().clear(),
                    Ok(_) => {}
                    Err(e) => break Err(format!("the terminal: {e}")),
                }
                dirty = true;
            }
            Ok(false) => {}
            Err(e) => break Err(format!("the terminal: {e}")),
        }
        let t = app.tick();
        if !t.is_empty() {
            dirty = true;
        }
        todo.extend(t);
        if app.quit {
            break Ok(());
        }
    };
    if app.busy && !app.run.is_empty() {
        // (leaving while an answer is written: it's ended there, as Esc would; the server keeps what there is)
        let _ = api.post(&format!("/api/askcat/chat/{}/stop", app.run), &serde_json::json!({}));
    }
    restore(enhanced);
    let _ = std::panic::take_hook();
    if let Some(id) = &app.chat.id {
        println!("{}  {}", chat::dim(&format!("askcat open {id}")), if app.chat.title.is_empty() { "" } else { app.chat.title.as_str() });
    }
    result
}

#[cfg(test)]
mod tests;
