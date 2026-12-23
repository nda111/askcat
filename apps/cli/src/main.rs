//! askcat in the terminal: a screen over the askcat server (CSW Studio). Chats are the account's askcat chats, the same as on the web;
//! the model's tools, keys and permissions stay on the server. `askcat code` starts OpenCode set up with the server and askcat-mcp.

mod api;
mod chat;
mod code;
mod config;
mod tui;

use api::{read_line, Api, VERSION};
use chat::Chat;
use config::Config;
use std::io::Write;
use std::path::PathBuf;
use std::sync::atomic::Ordering;

const HELP: &str = "askcat: chat with your CSW Studio server's models in the terminal

Usage:
  askcat                       a new chat (the same as `askcat chat`)
  askcat -c, --continue        go on with your newest chat (as on the web: made anywhere)
  askcat -r, --resume          pick one of your chats to go on with (newest first; type to search)
  askcat chat [-m MODEL] [-f FILE]…
  askcat ask [-m MODEL] [-f FILE]… QUESTION   one question, the answer printed (kept as a chat; QUESTION - reads stdin)
  askcat chats [WORDS…]        your chats, newest first; with words, those that have them
  askcat open CHAT_ID          a chat drawn (its newest messages), then go on with it
  askcat models                the models you may use (* the default)
  askcat model MODEL           the default model
  askcat login [--server URL] [--password [--user NAME] | --token TOKEN]
  askcat logout                the token ended on the server, and forgotten here
  askcat whoami
  askcat code [--with opencode|claude|codex] [THEIR ARGS…]   a coding agent with askcat's tools (askcat-mcp)
  askcat code --default opencode|claude|codex                the one started when --with isn't given
  askcat code --with opencode --web [--port 8096] [DIR]     OpenCode's web screen, on 127.0.0.1, with a password for the run
  askcat --version
  --plain                      no full screen: lines in and out (as it is anyway into a pipe or a file)

On a terminal, a chat is a full screen: the answer drawn as it's written (Markdown, code coloured), thinking and tools folded
(Ctrl+O opens them), a message box (Enter sends, Alt+Enter or Shift+Enter a new line, ↑/↓ what you sent, @FILE attaches, Esc stops
an answer, Ctrl-C twice leaves), and /new, /resume, /chats, /model, /mode, /apps, /skills, /files, /title, /help, /quit (/help says
more). Colours are the terminal's own; NO_COLOR leaves them out.
Plain (--plain, or not a terminal): /model [MODEL], /attach FILE, /new, /chats [WORDS], /open CHAT_ID, /resume, /help, /quit; a line
ending with \\ goes on to the next; Ctrl-C stops an answer being written (the server keeps what there is).

Signing in: `askcat login` asks your server's address and shows a code; type it in askcat's Settings → Tokens for agents → Connect a
device, choose what the program may do, and allow it. It keeps a token for askcat only (listed there, and ended there or by `askcat
logout`). --password signs in with your username and password instead (the password isn't kept); --token takes a token made there.
`askcat code` starts OpenCode, Claude Code or Codex with askcat's tools (--with, --default).
The sign-in is kept in the file `askcat login` names; ASKCAT_SERVER and ASKCAT_TOKEN stand in for it.";

fn main() {
    let _ = ctrlc::set_handler(|| {
        if code::RUNNING.load(Ordering::SeqCst) {
            // (Ctrl+C is the harness's own: askcat waits for it to end, then tidies up)
        } else if chat::WRITING.load(Ordering::SeqCst) {
            chat::STOP.store(true, Ordering::SeqCst);
        } else {
            eprintln!();
            std::process::exit(130);
        }
    });
    let args: Vec<String> = std::env::args().skip(1).collect();
    std::process::exit(match run(args) {
        Ok(code) => code,
        Err(e) => {
            eprintln!("askcat: {e}");
            1
        }
    });
}

fn signed_in() -> Result<(Config, Api), String> {
    let c = config::load();
    if c.server.is_empty() || c.token.is_empty() {
        return Err("not signed in: run `askcat login`".into());
    }
    let api = Api::new(&c.server, &c.token);
    Ok((c, api))
}

/// -m MODEL and -f FILE (any number) taken out of the arguments; the rest as they were
/// (the model, the files, the rest)
type Options = (Option<String>, Vec<PathBuf>, Vec<String>);

fn options(args: &[String]) -> Result<Options, String> {
    let (mut model, mut files, mut rest) = (None, vec![], vec![]);
    let mut it = args.iter();
    while let Some(a) = it.next() {
        match a.as_str() {
            "-m" | "--model" => model = Some(it.next().ok_or("-m: which model")?.clone()),
            "-f" | "--file" => files.push(PathBuf::from(it.next().ok_or("-f: which file")?)),
            _ => rest.push(a.clone()),
        }
    }
    for f in &files {
        if !f.is_file() {
            return Err(format!("{}: no such file", f.display()));
        }
    }
    Ok((model, files, rest))
}

/// The model a chat uses when none is named: the remembered default, else as askcat-web picks one (code::pick_model)
fn default_model(c: &Config, api: &Api) -> Result<String, String> {
    if !c.model.is_empty() {
        return Ok(c.model.clone());
    }
    code::pick_model(c, &api.models()?).ok_or_else(|| "there is no model to chat with on this server".into())
}

fn run(mut args: Vec<String>) -> Result<i32, String> {
    // (--plain: anywhere before a command that passes its arguments on (code), or a question's words)
    let cut = args.iter().position(|a| a == "code" || a == "ask").unwrap_or(args.len());
    let plain = args[..cut].iter().any(|a| a == "--plain") || !chat::screen_ok();
    args = args.iter().enumerate().filter(|(i, a)| *i >= cut || *a != "--plain").map(|(_, a)| a.clone()).collect();
    let cmd = args.first().map(String::as_str).unwrap_or("chat");
    let rest = if args.is_empty() { &args[..] } else { &args[1..] };
    match cmd {
        "-c" | "--continue" | "-r" | "--resume" => {
            let (c, api) = signed_in()?;
            let (model, files, words) = options(rest)?;
            if let Some(w) = words.first() {
                return Err(format!("{w}: not known (askcat --help)"));
            }
            let resume = matches!(cmd, "-r" | "--resume");
            if !plain {
                let m = model.map_or_else(|| default_model(&c, &api), Ok).unwrap_or_default();
                let server = c.server.clone();
                tui::run(api, &server, &m, if resume { tui::Start::Resume } else { tui::Start::Continue }, files)?;
                return Ok(0);
            }
            let id = if resume { pick_chat(&api)? } else { newest(&api)? };
            let mut chat = match id {
                Some(id) => Chat::open(&api, &id)?,
                None => {
                    eprintln!("{}", chat::dim("(no chats yet: a new one)"));
                    Chat::new(&model.clone().map_or_else(|| default_model(&c, &api), Ok)?)
                }
            };
            if let Some(m) = model {
                chat.model = m;
            }
            chat::print_turns(&chat.turns);
            talk_with(&api, chat, files)?;
        }
        "-h" | "--help" | "help" => println!("{HELP}"),
        "-V" | "--version" | "version" => println!("askcat {VERSION}"),
        "login" => login(rest)?,
        "logout" => {
            let (_, api) = signed_in()?;
            match api.delete("/api/core/token") {
                Ok(_) | Err(_) => {}
            }
            config::forget()?;
            println!("Signed out: the token is ended on the server and forgotten here.");
        }
        "whoami" => {
            let (c, api) = signed_in()?;
            let me = api.me()?;
            println!("{} on {}", me["username"].as_str().unwrap_or("?"), c.server);
        }
        "models" => {
            let (c, api) = signed_in()?;
            let chosen = default_model(&c, &api).unwrap_or_default();
            for m in api.models()? {
                let id = m["id"].as_str().unwrap_or("");
                println!("{} {id}", if id == chosen { "*" } else { " " });
            }
        }
        "model" => {
            let (_, api) = signed_in()?;
            let mut c = config::load_file();
            let want = rest.first().ok_or("which model? (`askcat models` lists them)")?;
            if !api.models()?.iter().any(|m| m["id"].as_str() == Some(want)) {
                return Err(format!("{want}: not among your models (`askcat models`)"));
            }
            c.model = want.clone();
            config::save(&c)?;
            println!("The default model is {want}.");
        }
        "chats" => {
            let (_, api) = signed_in()?;
            list_chats(&api, &rest.join(" "))?;
        }
        "open" => {
            let (_, api) = signed_in()?;
            let id = rest.first().ok_or("which chat? (`askcat chats` lists them)")?;
            let (model, files, _) = options(&rest[1..])?;
            if !plain {
                let (c, _) = signed_in()?;
                let server = c.server.clone();
                tui::run(api, &server, &model.unwrap_or_default(), tui::Start::Open(id.clone()), files)?;
                return Ok(0);
            }
            let mut chat = Chat::open(&api, id)?;
            if let Some(m) = model {
                chat.model = m;
            }
            chat::print_turns(&chat.turns);
            talk_with(&api, chat, files)?;
        }
        "ask" => {
            let (c, api) = signed_in()?;
            let (model, files, words) = options(rest)?;
            let mut q = words.join(" ");
            if q == "-" {
                q = api::read_all_stdin();
            }
            if q.trim().is_empty() && files.is_empty() {
                return Err("ask what?".into());
            }
            let mut chat = Chat::new(&model.map_or_else(|| default_model(&c, &api), Ok)?);
            chat.send(&api, q.trim(), &files)?;
            if chat.turns.last().is_some_and(|t| t.get("error").is_some()) {
                return Ok(1);
            }
        }
        "chat" => {
            let (c, api) = signed_in()?;
            let (model, files, words) = options(rest)?;
            if !words.is_empty() {
                return Err(format!("{}: not known (askcat --help)", words[0]));
            }
            let m = model.map_or_else(|| default_model(&c, &api), Ok)?;
            if !plain {
                let server = c.server.clone();
                tui::run(api, &server, &m, tui::Start::New, files)?;
                return Ok(0);
            }
            let chat = Chat::new(&m);
            if !files.is_empty() {
                return talk_with(&api, chat, files).map(|_| 0);
            }
            talk(&api, chat)?;
        }
        "code" => {
            let (c, _) = signed_in()?;
            return Ok(code::run(&c, rest));
        }
        other => return Err(format!("{other}: not known (askcat --help)")),
    }
    Ok(0)
}

fn ask_line(prompt: &str) -> Option<String> {
    eprint!("{prompt}");
    let _ = std::io::stderr().flush();
    read_line()
}

/// A name for the token this computer gets: "askcat-cli on <host>"
fn token_name() -> String {
    let host = std::env::var("HOSTNAME").ok().or_else(|| std::env::var("COMPUTERNAME").ok()).or_else(|| std::fs::read_to_string("/etc/hostname").ok())
        .map(|h| h.trim().to_string()).filter(|h| !h.is_empty());
    format!("askcat-cli{}", host.map(|h| format!(" on {h}")).unwrap_or_default())
}

fn login(args: &[String]) -> Result<(), String> {
    let mut c = config::load_file();
    let (mut server, mut token, mut user, mut from_stdin, mut password) = (None, None, None, false, false);
    let mut it = args.iter();
    while let Some(a) = it.next() {
        match a.as_str() {
            "--server" => server = it.next().cloned(),
            "--token" => token = it.next().cloned(),
            "--password" => password = true,
            "--user" => {
                user = it.next().cloned();
                password = true;
            }
            "--password-stdin" => {
                from_stdin = true;
                password = true;
            }
            other => return Err(format!("{other}: not known (askcat login [--server URL] [--password [--user NAME] [--password-stdin] | --token TOKEN])")),
        }
    }
    let server = match server {
        Some(s) => s,
        None => {
            let was = if c.server.is_empty() { String::new() } else { format!(" [{}]", c.server) };
            let got = ask_line(&format!("Your CSW Studio server's address (as you open it, e.g. https://box.example.ts.net){was}: ")).unwrap_or_default();
            if got.trim().is_empty() { c.server.clone() } else { got }
        }
    };
    let server = server.trim().trim_end_matches('/').to_string();
    if !(server.starts_with("https://") || server.starts_with("http://")) {
        return Err("the address begins with https:// (or http:// on this computer)".into());
    }
    let secret = |prompt: &str| -> Result<String, String> {
        if from_stdin { read_line().ok_or_else(|| "nothing on stdin".to_string()) } else { rpassword::prompt_password(prompt).map_err(|e| e.to_string()) }
    };
    let token = match token {
        Some(t) => t,
        None if password => {
            // (the fallback: signing in with the password, as the server's own page does; that sign-in itself isn't kept)
            let user = match user {
                Some(u) => u,
                None => ask_line("Username: ").unwrap_or_default(),
            };
            let pw = secret("Password: ")?;
            api::token_by_password(&server, user.trim(), &pw, &token_name(), || secret("Two-step code: ").unwrap_or_default())?
        }
        None => api::device_login(&server, &token_name(), |code, link| {
            println!("To sign in, open askcat and type this code in Settings → Tokens for agents → Connect a device:\n\n    {code}\n\n{link}\n(or your server's own askcat page). Waiting… (Ctrl-C to give up)");
        })?,
    };
    let token = token.trim().to_string();
    let api = Api::new(&server, &token);
    let me = api.me()?;
    api.models().map_err(|e| format!("signed in, but askcat isn't open to this account: {e}"))?;
    let scopes = api.get("/api/askcat/tokens/this").ok().and_then(|v| v["scopes"].as_array().map(|a| a.iter().filter_map(|x| x.as_str()).collect::<Vec<_>>().join(", "))).unwrap_or_default();
    if c.server != server {
        c.model.clear();
    }
    c.server = server;
    c.token = token;
    config::save(&c)?;
    println!("Signed in as {} on {}{}. (Kept in {})", me["username"].as_str().unwrap_or("?"), c.server, if scopes.is_empty() { String::new() } else { format!(", allowed to: {scopes}") }, config::path().display());
    Ok(())
}

pub fn day(ms: f64) -> String {
    // (YYYY-MM-DD, UTC: enough to tell chats apart without a calendar library)
    let days = (ms / 86_400_000.0).floor() as i64;
    let (z, era) = { let z = days + 719_468; (z, if z >= 0 { z } else { z - 146_096 } / 146_097) };
    let doe = z - era * 146_097;
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    format!("{:04}-{m:02}-{d:02}", yoe + era * 400 + if m <= 2 { 1 } else { 0 })
}

/// The account's newest chat (None: it has none)
fn newest(api: &Api) -> Result<Option<String>, String> {
    Ok(api.chats("", 1)?["chats"][0]["id"].as_str().map(String::from))
}

/// One of the account's chats, picked by its number (plain `askcat -r`): words search them, Enter alone takes the newest
fn pick_chat(api: &Api) -> Result<Option<String>, String> {
    let mut q = String::new();
    loop {
        let got = api.chats(&q, 20)?;
        let chats = got["chats"].as_array().cloned().unwrap_or_default();
        if chats.is_empty() {
            if q.is_empty() {
                return Ok(None);
            }
            eprintln!("No chat has those words.");
        }
        for (i, c) in chats.iter().enumerate() {
            let sub = c["snippet"].as_str().filter(|s| !s.is_empty()).or(c["first"].as_str()).unwrap_or("");
            eprintln!("{:>3}  {}  {}  {}", i + 1, tui::app::ago(c["at"].as_f64().unwrap_or(0.0), api::now_ms()), c["title"].as_str().filter(|t| !t.is_empty()).unwrap_or("(untitled)"), chat::dim(c["model"].as_str().unwrap_or("")));
            if !sub.is_empty() {
                eprintln!("     {}", chat::dim(sub));
            }
        }
        let Some(said) = ask_line("Which? (a number; words search; Enter: the first) ") else {
            return Err("no chat picked".into());
        };
        let said = said.trim();
        if said.is_empty() {
            return Ok(chats.first().and_then(|c| c["id"].as_str()).map(String::from));
        }
        if let Ok(n) = said.parse::<usize>() {
            if let Some(c) = chats.get(n.wrapping_sub(1)) {
                return Ok(c["id"].as_str().map(String::from));
            }
            eprintln!("{n}: not in the list");
            continue;
        }
        q = said.to_string();
    }
}

fn list_chats(api: &Api, q: &str) -> Result<(), String> {
    let got = api.chats(q, 30)?;
    let chats = got["chats"].as_array().cloned().unwrap_or_default();
    if chats.is_empty() {
        println!("{}", if q.is_empty() { "No chats yet." } else { "No chat has those words." });
    }
    for c in &chats {
        println!("{}  {}  {}", c["id"].as_str().unwrap_or(""), day(c["at"].as_f64().unwrap_or(0.0)), c["title"].as_str().filter(|t| !t.is_empty()).unwrap_or("(untitled)"));
        if let Some(s) = c["snippet"].as_str().filter(|s| !s.is_empty()) {
            println!("    {}", chat::dim(s));
        }
    }
    if got["more"].as_bool().unwrap_or(false) {
        println!("{}", chat::dim("(more: narrow it with words)"));
    }
    Ok(())
}

fn talk(api: &Api, chat: Chat) -> Result<(), String> {
    talk_with(api, chat, vec![])
}

/// The chat, a line at a time: the person's words, or a /command
fn talk_with(api: &Api, mut chat: Chat, mut files: Vec<PathBuf>) -> Result<(), String> {
    eprintln!("{}", chat::dim(&format!("{} · {} · /help for commands", if chat.id.is_some() { chat.title.as_str() } else { "a new chat" }, chat.model)));
    loop {
        let mut text = String::new();
        let mut prompt = format!("{}> ", if files.is_empty() { String::new() } else { format!("[{} attached] ", files.len()) });
        loop {
            let Some(line) = ask_line(&prompt) else {
                return Ok(());
            };
            if let Some(more) = line.strip_suffix('\\') {
                text.push_str(more);
                text.push('\n');
                prompt = "… ".into();
                continue;
            }
            text.push_str(&line);
            break;
        }
        let t = text.trim();
        if t.is_empty() {
            continue;
        }
        if let Some(c) = t.strip_prefix('/') {
            let (name, arg) = c.split_once(' ').map(|(a, b)| (a, b.trim())).unwrap_or((c, ""));
            match name {
                "quit" | "exit" | "q" => return Ok(()),
                "help" | "?" => eprintln!("/model [MODEL]  /attach FILE  /new  /chats [WORDS]  /open CHAT_ID  /resume  /quit"),
                "resume" => match pick_chat(api).and_then(|id| id.ok_or_else(|| "no chats yet".to_string())).and_then(|id| Chat::open(api, &id)) {
                    Ok(c) => {
                        chat = c;
                        files.clear();
                        chat::print_turns(&chat.turns);
                    }
                    Err(e) => eprintln!("askcat: {e}"),
                },
                "model" if arg.is_empty() => {
                    for m in api.models()? {
                        let id = m["id"].as_str().unwrap_or("");
                        eprintln!("{} {id}", if id == chat.model { "*" } else { " " });
                    }
                }
                "model" => {
                    if api.models()?.iter().any(|m| m["id"].as_str() == Some(arg)) {
                        chat.model = arg.to_string();
                        eprintln!("{}", chat::dim(&format!("(now {arg})")));
                    } else {
                        eprintln!("{arg}: not among your models (/model lists them)");
                    }
                }
                "attach" | "a" => {
                    let p = PathBuf::from(arg);
                    if p.is_file() {
                        files.push(p);
                    } else {
                        eprintln!("{arg}: no such file");
                    }
                }
                "new" => {
                    chat = Chat::new(&chat.model);
                    files.clear();
                    eprintln!("{}", chat::dim("(a new chat)"));
                }
                "chats" => {
                    if let Err(e) = list_chats(api, arg) {
                        eprintln!("askcat: {e}");
                    }
                }
                "open" => match Chat::open(api, arg) {
                    Ok(c) => {
                        chat = c;
                        files.clear();
                        chat::print_turns(&chat.turns);
                    }
                    Err(e) => eprintln!("askcat: {e}"),
                },
                _ => eprintln!("/{name}: not known (/help)"),
            }
            continue;
        }
        match chat.send(api, t, &files) {
            Ok(()) => files.clear(),
            Err(e) => eprintln!("askcat: {e}"),
        }
    }
}

#[cfg(test)]
mod tests {
    #[test]
    fn days() {
        assert_eq!(super::day(0.0), "1970-01-01");
        assert_eq!(super::day(1_766_361_600_000.0), "2025-12-22");
        assert_eq!(super::day(951_782_400_000.0), "2000-02-29");
    }
}
