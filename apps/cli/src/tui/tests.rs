//! The screen drawn on a made-up terminal (ratatui's TestBackend): what's on it after keys and the server's news

use super::app::{self, Action, App, Msg, Pick};
use super::md::Theme;
use super::view;
use crate::chat::{Access, Step, Update};
use crossterm::event::{KeyCode, KeyEvent, KeyModifiers};
use ratatui::backend::TestBackend;
use ratatui::style::Color;
use ratatui::Terminal;
use serde_json::json;

const TH: Theme = Theme { colour: true };

fn screen(app: &App, w: u16, h: u16) -> (String, ratatui::buffer::Buffer) {
    let mut t = Terminal::new(TestBackend::new(w, h)).unwrap();
    t.draw(|f| view::draw(f, app, &TH)).unwrap();
    let buf = t.backend().buffer().clone();
    let mut s = String::new();
    for y in 0..h {
        for x in 0..w {
            s.push_str(buf[(x, y)].symbol());
        }
        s.push('\n');
    }
    (s, buf)
}

fn key(c: KeyCode) -> KeyEvent {
    KeyEvent::new(c, KeyModifiers::NONE)
}

fn ctrl(c: char) -> KeyEvent {
    KeyEvent::new(KeyCode::Char(c), KeyModifiers::CONTROL)
}

fn typed(app: &mut App, s: &str) -> Vec<Action> {
    let mut out = vec![];
    for ch in s.chars() {
        out.extend(app.key(key(KeyCode::Char(ch))));
    }
    out
}

fn app() -> App {
    let mut a = App::new("https://box.example.ts.net", "ollama/gemma4:e4b");
    a.user = "boss".into();
    a
}

#[test]
fn an_answer_streams_in_with_markdown_folded_thinking_and_tool_lines() {
    let mut a = app();
    let acts = typed(&mut a, "what's in my files?");
    assert!(acts.is_empty());
    let acts = a.key(key(KeyCode::Enter));
    assert_eq!(acts, [Action::Send { text: "what's in my files?".into(), files: vec![] }]);
    assert!(a.busy && a.input.is_empty());
    assert_eq!(a.chat.mode.as_deref(), Some("read"), "a new chat starts in the account's mode");
    let run = "r1".to_string();
    a.on(Msg::Up(run.clone(), Update::Thought("Let me look at the files first.".into())));
    let (s, _) = screen(&a, 70, 20);
    assert!(s.contains("thinking… (Ctrl+O shows it)"), "{s}");
    a.on(Msg::Up(run.clone(), Update::Steps(vec![Step { kind: "run", what: "ls: ~/files".into(), state: "done".into(), out: "notes.md\nplan.pdf".into() }])));
    a.on(Msg::Up(run.clone(), Update::Text("## Your files\n\n- **notes.md**\n- plan.pdf\n\n```python\nprint('hi')\n```\n".into())));
    let (s, buf) = screen(&a, 70, 24);
    assert!(s.contains("› what's in my files?"), "{s}");
    assert!(s.contains("● ollama/gemma4:e4b"), "{s}");
    assert!(s.contains("▸ thought (7 words) · Ctrl+O opens"), "{s}");
    assert!(s.contains("✓ run ls: ~/files"), "{s}");
    assert!(!s.contains("plan.pdf\n") || !s.contains("│ notes.md"), "the tool's result is folded");
    assert!(s.contains("Your files") && s.contains("• notes.md") && s.contains("│ print('hi')"), "{s}");
    assert!(s.contains("Esc stops the answer"), "{s}");
    // (the terminal's own colours: never a background)
    assert!(buf.content.iter().all(|c| c.bg == Color::Reset), "no background colour anywhere");
    assert_eq!(a.key(key(KeyCode::Esc)), [Action::Stop]);
    // Ctrl+O opens the thinking and what the tool gave
    a.key(ctrl('o'));
    let (s, _) = screen(&a, 70, 30);
    assert!(s.contains("┊ Let me look at the files first.") && s.contains("│ notes.md") && s.contains("│ plan.pdf"), "{s}");
    a.on(Msg::Up(run.clone(), Update::Usage(json!({"usage": {"prompt_tokens": 2400}, "summed": 3}))));
    let mut done = a.chat.clone();
    done.id = Some("c1".into());
    a.on(Msg::Finished(Box::new(done), Ok(())));
    assert!(!a.busy);
    a.models = vec![json!({"id": "ollama/gemma4:e4b", "context_window": 32768})];
    let (s, _) = screen(&a, 120, 30);
    assert!(s.contains("box.example.ts.net · boss · ollama/gemma4:e4b · mode: read"), "{s}");
    assert!(s.contains("context 2.4k/32k (7%)") && s.contains("summary of the first 3 exchanges"), "{s}");
}

#[test]
fn a_card_asks_in_the_screen() {
    let mut a = app();
    typed(&mut a, "tidy my tabs");
    a.key(key(KeyCode::Enter));
    a.on(Msg::Up("r9".into(), Update::Ask(json!({"id": "k1", "tool": "tabcat__close_tabs", "kind": "change", "what": "Close 3 tabs:\n- a.example\n- b.example"}))));
    let (s, _) = screen(&a, 72, 22);
    assert!(s.contains("askcat would use tabcat__close_tabs") && s.contains("Close 3 tabs:") && s.contains("- b.example"), "{s}");
    assert!(s.contains("[y] once") && s.contains("[a] for this chat") && s.contains("[n] no") && s.contains("[e] no, and say why"), "{s}");
    // typing goes to the card, not the message box
    assert_eq!(a.key(key(KeyCode::Char('a'))), [Action::Answer { run: "r9".into(), card: "k1".into(), say: "chat".into(), words: String::new() }]);
    assert!(a.card.is_none() && a.input.is_empty());
    // what can't be undone: no "for this chat"; [e] takes words
    a.on(Msg::Up("r9".into(), Update::Ask(json!({"id": "k2", "tool": "dbcat__delete", "kind": "lasting", "what": "Delete report.pdf"}))));
    let (s, _) = screen(&a, 72, 22);
    assert!(!s.contains("[a] for this chat"), "{s}");
    assert!(a.key(key(KeyCode::Char('a'))).is_empty());
    a.key(key(KeyCode::Char('e')));
    typed(&mut a, "keep it");
    let (s, _) = screen(&a, 72, 22);
    assert!(s.contains("Why not? keep it"), "{s}");
    assert_eq!(a.key(key(KeyCode::Enter)), [Action::Answer { run: "r9".into(), card: "k2".into(), say: "no".into(), words: "keep it".into() }]);
    // settled elsewhere (the web): gone
    a.on(Msg::Up("r9".into(), Update::Ask(json!({"id": "k3", "tool": "x", "kind": "change", "what": "y"}))));
    a.on(Msg::Up("r9".into(), Update::AskGone));
    assert!(a.card.is_none());
}

#[test]
fn the_resume_picker_searches_and_opens() {
    let mut a = app();
    let acts = a.resume("");
    assert_eq!(acts, [Action::Chats(String::new())]);
    let now = crate::api::now_ms();
    a.on(Msg::Chats(String::new(), Ok(json!({"chats": [
        {"id": "c2", "title": "Trip to Jeju", "model": "ollama/a", "at": now - 120_000.0, "turns": 4, "first": "plan a 3-day trip"},
        {"id": "c1", "title": "", "model": "openai/gpt", "at": now - 3.0 * 86_400_000.0, "turns": 2, "first": "hello"},
    ], "more": false}))));
    let (s, _) = screen(&a, 90, 24);
    assert!(s.contains("Resume a chat") && s.contains("› Trip to Jeju") && s.contains("2m ago · ollama/a · 4 messages") && s.contains("plan a 3-day trip"), "{s}");
    assert!(s.contains("(untitled)") && s.contains("3d ago · openai/gpt"), "{s}");
    // typing searches (on the server, once typing pauses)
    typed(&mut a, "jeju");
    assert!(a.tick().is_empty(), "not at once");
    std::thread::sleep(std::time::Duration::from_millis(300));
    assert_eq!(a.tick(), [Action::Chats("jeju".into())]);
    a.on(Msg::Chats(String::new(), Ok(json!({"chats": []}))));
    assert_eq!(a.picker.as_ref().unwrap().rows.len(), 2, "an older search's answer is left");
    a.on(Msg::Chats("jeju".into(), Ok(json!({"chats": [{"id": "c2", "title": "Trip to Jeju", "model": "ollama/a", "at": now, "turns": 4, "snippet": "…a day in Jeju…"}]}))));
    let (s, _) = screen(&a, 90, 24);
    assert!(s.contains("Search: jeju") && s.contains("…a day in Jeju…"), "{s}");
    assert_eq!(a.key(key(KeyCode::Enter)), [Action::Open("c2".into())]);
    assert!(a.picker.is_none());
    // opened: its messages drawn
    let mut c = crate::chat::Chat::new("ollama/a");
    c.id = Some("c2".into());
    c.title = "Trip to Jeju".into();
    c.turns = vec![json!({"role": "user", "content": "plan a 3-day trip", "at": 1}), json!({"role": "assistant", "content": "Day 1: **Hallasan**", "model": "ollama/a", "at": 2})];
    a.on(Msg::Opened(Ok(Box::new(c))));
    let (s, _) = screen(&a, 90, 24);
    assert!(s.contains("Trip to Jeju · 2 messages") && s.contains("› plan a 3-day trip") && s.contains("Day 1: Hallasan"), "{s}");
}

#[test]
fn commands_complete_and_run() {
    let mut a = app();
    typed(&mut a, "/re");
    let (s, _) = screen(&a, 80, 20);
    assert!(s.contains("/resume") && s.contains("Tab completes"), "{s}");
    assert_eq!(a.key(key(KeyCode::Enter)), [Action::Chats(String::new())], "Enter takes the completion, and runs it");
    assert_eq!(a.picker.as_ref().unwrap().kind, Pick::Chats);
    a.key(key(KeyCode::Esc));
    assert!(a.picker.is_none());
    typed(&mut a, "/mode plan");
    assert!(a.key(key(KeyCode::Enter)).is_empty(), "a new chat's mode: kept for its first message");
    assert_eq!(a.chat.mode.as_deref(), Some("plan"));
    a.chat.id = Some("c1".into());
    typed(&mut a, "/mode all");
    let acts = a.key(key(KeyCode::Enter));
    assert!(matches!(&acts[..], [Action::Save(v)] if v["mode"] == "all" && v["id"] == "c1" && v["k"] == "chat"), "{acts:?}");
    typed(&mut a, "/title Jeju plans");
    let acts = a.key(key(KeyCode::Enter));
    assert!(matches!(&acts[..], [Action::Save(v)] if v["title"] == "Jeju plans" && v["named"] == true), "{acts:?}");
    typed(&mut a, "/nope");
    a.key(key(KeyCode::Enter));
    let (s, _) = screen(&a, 80, 20);
    assert!(s.contains("/nope: not known"), "{s}");
    assert_eq!(a.input.text(), "/nope", "kept, to be put right");
    a.key(ctrl('u'));
    typed(&mut a, "/help");
    a.key(key(KeyCode::Enter));
    let (s, _) = screen(&a, 100, 50);
    assert!(s.contains("/apps") && s.contains("Esc stops an answer"), "{s}");
    // ↑: what was sent before
    a.key(key(KeyCode::Up));
    assert_eq!(a.input.text(), "/help");
}

#[test]
fn the_apps_menu_sets_read_only_or_all() {
    let mut a = app();
    a.chat.id = Some("c1".into());
    typed(&mut a, "/apps");
    assert_eq!(a.key(key(KeyCode::Enter)), [Action::Apps]);
    a.on(Msg::Apps(Ok(vec![
        json!({"name": "dbcat", "tools": 6, "reads": 4, "changes": 2}),
        json!({"name": "tabcat", "tools": 3, "reads": 3, "changes": 0}),
        json!({"name": "bibcat", "admin": true}),
        json!({"mcp": true, "name": "notes", "host": "mcp.example.org", "tools": [{"name": "find"}, {"name": "add"}], "needs_key": true, "key_here": true}),
        json!({"mcp": true, "name": "locked", "host": "x.example.org", "tools": [], "needs_key": true, "key_here": false}),
    ])));
    let (s, _) = screen(&a, 130, 20);
    assert!(s.contains("[off] dbcat") && s.contains("6 tools · reads and changes") && s.contains("kept from you by the admin"), "{s}");
    assert!(s.contains("[off] notes (MCP)") && s.contains("2 tools · mcp.example.org") && s.contains("its key isn't given to this token"), "the MCP servers after the apps: {s}");
    a.key(key(KeyCode::Char(' ')));
    assert_eq!((a.chat.apps.clone(), a.chat.levels.get("dbcat").cloned()), (vec!["dbcat".to_string()], Some("read".to_string())), "on, Read only (the web's shape: apps and levels)");
    a.key(key(KeyCode::Char(' ')));
    assert_eq!((a.chat.apps.clone(), a.chat.levels.get("dbcat").cloned()), (vec!["dbcat".to_string()], Some("all".to_string())));
    a.key(key(KeyCode::Down));
    a.key(key(KeyCode::Right));
    a.key(key(KeyCode::Down));
    a.key(key(KeyCode::Char(' ')));
    assert!(!a.chat.apps.contains(&"bibcat".to_string()), "the admin's: not changed");
    a.key(key(KeyCode::Down));
    a.key(key(KeyCode::Char(' ')));
    a.key(key(KeyCode::Char(' ')));
    assert_eq!(a.chat.mcp.get("notes").map(String::as_str), Some("all"), "an MCP server: off → read only → all");
    a.key(key(KeyCode::Down));
    a.key(key(KeyCode::Char(' ')));
    assert!(!a.chat.mcp.contains_key("locked"), "one whose key this token hasn't: not turned on");
    let acts = a.key(key(KeyCode::Enter));
    assert!(
        matches!(&acts[..], [Action::Save(v)] if v["apps"] == json!(["dbcat", "tabcat"]) && v["levels"] == json!({"dbcat": "all", "tabcat": "read"}) && v["mcp"] == json!({"notes": "all"})),
        "{acts:?}"
    );
    let (s, _) = screen(&a, 140, 20);
    assert!(s.contains("Apps in this chat: dbcat, tabcat (read only), notes (MCP)."), "{s}");
    let body = a.chat.body("r", "c1", "t", 1.0);
    assert_eq!((&body["apps"], &body["app_levels"], &body["mcp"]), (&json!(["dbcat", "tabcat"]), &json!({"dbcat": "all", "tabcat": "read"}), &json!({"notes": "all"})), "/chat's names");
}

#[test]
fn an_apps_default_level_follows_the_model() {
    let mut a = app();
    a.models = vec![json!({"id": "ollama/gemma", "server": true}), json!({"id": "oa/gpt", "owned_by": "oa"})];
    a.chat.apps = vec!["dbcat".into()];
    a.chat.model = "ollama/gemma".into();
    assert_eq!(a.chat.access("dbcat", a.local()), Access::Read, "the server's own model: Read only");
    a.chat.model = "oa/gpt".into();
    assert_eq!(a.chat.access("dbcat", a.local()), Access::All, "an outside one: All");
    a.chat.levels.insert("dbcat".into(), "read".into());
    assert_eq!(a.chat.access("dbcat", a.local()), Access::Read, "as set");
}

#[test]
fn narrow_terminals_still_work_and_ctrl_c_twice_leaves() {
    let mut a = app();
    a.chat.apps = vec!["dbcat".into(), "tabcat".into()];
    a.usage = Some(1200);
    a.on(Msg::Opened(Ok({
        let mut c = crate::chat::Chat::new("ollama/gemma4:e4b");
        c.id = Some("c".into());
        c.turns = vec![json!({"role": "assistant", "content": "| a | b |\n|---|---|\n| one long cell here | two |", "at": 1})];
        Box::new(c)
    })));
    for (w, h) in [(40, 12), (24, 8), (12, 6)] {
        let (s, _) = screen(&a, w, h);
        let last = s.lines().nth(h as usize - 1).unwrap();
        assert!(last.trim_end().chars().count() <= w as usize, "{s}");
    }
    let st = view::status(&a, 40);
    assert!(st.contains("ollama/gemma4:e4b"), "{st}");
    assert!(a.key(ctrl('c')).is_empty());
    let (s, _) = screen(&a, 40, 12);
    assert!(s.contains("Ctrl-C again to leave"), "{s}");
    assert_eq!(a.key(ctrl('c')), [Action::Quit]);
    assert!(a.quit);
}

#[test]
fn files_attach_by_at_and_long_pastes_are_kept_whole() {
    let dir = std::env::temp_dir().join(format!("askcat-tui-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    std::fs::write(dir.join("report.md"), "x").unwrap();
    let mut a = app();
    a.here = dir.clone();
    typed(&mut a, "sum up @rep");
    let (s, _) = screen(&a, 80, 20);
    assert!(s.contains("@report.md"), "{s}");
    a.key(key(KeyCode::Tab));
    assert_eq!(a.input.text(), "sum up @report.md");
    let long = "word ".repeat(300);
    a.paste(&format!(" {long}"));
    assert!(a.input.text().contains("[paste #1: 1 lines]"));
    let acts = a.key(key(KeyCode::Enter));
    match &acts[..] {
        [Action::Send { text, files }] => {
            assert_eq!(files, &[dir.join("report.md")]);
            assert!(text.starts_with("sum up") && text.contains(long.trim()), "{text}");
        }
        other => panic!("{other:?}"),
    }
    let (s, _) = screen(&a, 80, 20);
    assert!(s.contains("+ report.md"), "{s}");
    let _ = std::fs::remove_dir_all(&dir);
}

fn mouse(a: &mut App, kind: crossterm::event::MouseEventKind, x: u16, y: u16, shift: bool) -> Vec<Action> {
    a.mouse(crossterm::event::MouseEvent { kind, column: x, row: y, modifiers: if shift { KeyModifiers::SHIFT } else { KeyModifiers::NONE } })
}

/// The cell where these words begin on the screen
fn find(s: &str, words: &str) -> (u16, u16) {
    for (y, line) in s.lines().enumerate() {
        if let Some(i) = line.find(words) {
            return (line[..i].chars().count() as u16, y as u16);
        }
    }
    panic!("{words:?} not on the screen:\n{s}");
}

#[test]
fn a_drag_selects_and_copies_a_double_click_a_word_and_shift_is_the_terminals() {
    use crossterm::event::{MouseButton, MouseEventKind as K};
    let mut a = app();
    a.note("hello brave new world");
    a.note("a second line here");
    let (s, _) = screen(&a, 70, 16);
    let (x, y) = find(&s, "brave");
    // (a drag, from "brave" to the end of "new": copied as it's let go of, by OSC 52)
    assert!(mouse(&mut a, K::Down(MouseButton::Left), x, y, false).is_empty());
    mouse(&mut a, K::Drag(MouseButton::Left), x + 4, y, false);
    mouse(&mut a, K::Drag(MouseButton::Left), x + 8, y, false);
    assert_eq!(mouse(&mut a, K::Up(MouseButton::Left), x + 8, y, false), [Action::Copy("brave new".into())]);
    let (s, buf) = screen(&a, 70, 16);
    let lit: String = (0..70).filter(|&c| buf[(c, y)].modifier.contains(ratatui::style::Modifier::REVERSED)).map(|c| buf[(c, y)].symbol().to_string()).collect();
    assert_eq!(lit, "brave new", "drawn reversed while it's selected");
    assert!(s.contains("Copied 9 characters"), "{s}");
    assert_eq!(super::select::osc52("brave new"), "\x1b]52;c;YnJhdmUgbmV3\x07");
    // (over two lines, dragged upwards)
    let (x2, y2) = find(&s, "second");
    mouse(&mut a, K::Down(MouseButton::Left), x2 + 5, y2, false);
    assert_eq!(mouse(&mut a, K::Drag(MouseButton::Left), x + 10, y, false), []);
    assert_eq!(mouse(&mut a, K::Up(MouseButton::Left), x + 10, y, false), [Action::Copy("world\n\n   a second".into())], "as drawn: a note's own indent too");
    // (a double-click: the word)
    mouse(&mut a, K::Down(MouseButton::Left), x + 1, y, false);
    mouse(&mut a, K::Up(MouseButton::Left), x + 1, y, false);
    assert_eq!(mouse(&mut a, K::Down(MouseButton::Left), x + 1, y, false), [Action::Copy("brave".into())]);
    // (a click alone copies nothing; a key lets the selection go)
    mouse(&mut a, K::Down(MouseButton::Left), x2, y2, false);
    std::thread::sleep(std::time::Duration::from_millis(app::DOUBLE_MS + 50));
    assert!(mouse(&mut a, K::Up(MouseButton::Left), x2, y2, false).is_empty() && a.sel.is_none());
    a.sel = Some(super::select::Sel { from: (0, 0), to: (0, 3) });
    a.key(key(KeyCode::Char('x')));
    assert!(a.sel.is_none());
    // (Shift held: left to the terminal)
    assert!(mouse(&mut a, K::Down(MouseButton::Left), x, y, true).is_empty() && a.sel.is_none());
    // (the wheel still scrolls)
    for n in 0..40 {
        a.note(&format!("line {n}"));
    }
    screen(&a, 70, 16);
    mouse(&mut a, K::ScrollUp, 5, 5, false);
    assert!(a.top.is_some(), "scrolled up by the wheel");
}
