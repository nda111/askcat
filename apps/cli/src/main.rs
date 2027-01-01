//! askcat in the terminal: a small launcher. It signs in to the askcat server (CSW Studio), and starts OpenCode set up with the server
//! as its model provider and askcat-mcp (askcat's tools): plain `askcat` is `askcat code --with opencode`. It has no chat screen of its
//! own (task 51: the full-screen chat went). Chats made in OpenCode are OpenCode's; after each run askcat sends a read-only copy of the
//! changed ones to the askcat server, for askcat web's list ("In the terminal": sync.rs; `--no-sync`, `askcat code --sync off`).

mod api;
mod ask;
mod code;
mod config;
mod sync;

use api::{read_line, Api, VERSION};
use config::Config;
use std::io::Write;
use std::sync::atomic::Ordering;

const HELP: &str = "askcat: OpenCode on your CSW Studio server's models, with your apps' tools (askcat-mcp)

Usage:
  askcat [OPENCODE ARGS…]      OpenCode, set up with askcat as its model provider and askcat-mcp (as `askcat code --with opencode`)
  askcat -c, --continue        OpenCode's last session, continued (OpenCode's own --continue)
  askcat -r, --resume SESSION  an OpenCode session by its id (OpenCode's own --session); OpenCode has no flag that lets you pick one:
                               `askcat session list` lists them (OpenCode's own), or pick one inside OpenCode
  askcat -m, --model MODEL     the askcat model OpenCode starts on (else your default: `askcat model`, else the server's)
  askcat run [-c | -s SESSION] MESSAGE…   one message, the answer printed (OpenCode's own `run`)
  askcat ask [-m MODEL] [--temp] QUESTION…  one question to askcat itself (`-`, or a pipe: from stdin), the answer printed as it's
                               written; kept in askcat web's chats (--temp: nothing kept). If it needs your approval, it says where
                               to open it in askcat web and ends with 3
  askcat --web [--port 8096] [DIR]        OpenCode's web screen, on 127.0.0.1, with a password made for the run
  askcat code [--with opencode|claude|codex] [THEIR ARGS…]   the same, or Claude Code or Codex with askcat-mcp (`askcat code --help`)
  askcat code --default opencode|claude|codex                the one `askcat code` starts when --with isn't given
  askcat --no-sync             this run's OpenCode sessions not sent to askcat web; `askcat code --sync off`: never (on: the default)
  askcat models                the models you may use (* the default)
  askcat model MODEL           the default model
  askcat login [--server URL] [--password [--user NAME] | --token TOKEN]
  askcat logout                the token ended on the server, and forgotten here
  askcat whoami
  askcat --version

Anything else after `askcat` goes to OpenCode as it is (its folder, its subcommands: `askcat models` is askcat's own, `askcat code
models` OpenCode's). OpenCode keeps its sessions on this computer. After each run, askcat sends a read-only copy of the sessions that
changed to your askcat server, shown in askcat web's list under \"In the terminal\": their titles, times, the last name of their folder
(never its path) and their words, each tool as one short line (no tool output, no file). askcat web's chats aren't in OpenCode.

Signing in: `askcat login` asks your server's address and shows a code; type it in askcat's Settings → Tokens for agents → Connect a
device, choose what the program may do, and allow it. It keeps a token for askcat only (listed there, and ended there or by `askcat
logout`). --password signs in with your username and password instead (the password isn't kept); --token takes a token made there.
The sign-in is kept in the file `askcat login` names; ASKCAT_SERVER and ASKCAT_TOKEN stand in for it. askcat-mcp reads it too, so
Claude Code and Codex can reach your apps by it (askcat's Settings → Claude Code and Codex says how).";

/// What askcat had before its own terminal chat went (task 51): said plainly, never passed on to OpenCode as a folder's name
fn gone(cmd: &str) -> Option<String> {
    let why = "askcat's own terminal chat is gone: `askcat` now starts OpenCode on your askcat models (askcat --help), and your askcat chats are on askcat web";
    match cmd {
        "chat" | "chats" | "open" | "--plain" => Some(format!("{cmd}: {why}. For one question: askcat ask \"QUESTION\".")),
        _ => None,
    }
}

fn main() {
    let _ = ctrlc::set_handler(|| {
        if code::SYNCING.load(Ordering::SeqCst) {
            std::process::exit(code::EXIT.load(Ordering::SeqCst)); // (OpenCode's run is over: its own exit code, the sending given up)
        } else if code::RUNNING.load(Ordering::SeqCst) {
            // (Ctrl+C is the harness's own: askcat waits for it to end, then tidies up)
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

/// The model used when none is named: the remembered default, else as askcat-web picks one (code::pick_model)
fn default_model(c: &Config, api: &Api) -> Result<String, String> {
    if !c.model.is_empty() {
        return Ok(c.model.clone());
    }
    code::pick_model(c, &api.models()?).ok_or_else(|| "there is no model on this server".into())
}

fn run(args: Vec<String>) -> Result<i32, String> {
    let cmd = args.first().map(String::as_str).unwrap_or("");
    let rest = if args.is_empty() { &args[..] } else { &args[1..] };
    if let Some(why) = gone(cmd) {
        return Err(why);
    }
    match cmd {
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
        "ask" => {
            let (c, api) = signed_in()?;
            let a = ask::parse(rest)?;
            let model = match &a.model {
                Some(m) => m.clone(),
                None => default_model(&c, &api)?,
            };
            return ask::run(&api, &model, &a);
        }
        "code" => {
            let (c, _) = signed_in()?;
            return Ok(code::run(&c, rest));
        }
        _ => {
            // (plain `askcat`, and anything else: OpenCode, its arguments passed on)
            let (c, _) = signed_in()?;
            let mut with = vec!["--with".to_string(), "opencode".to_string()];
            with.extend(args.iter().cloned());
            return Ok(code::run(&c, &with));
        }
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

#[cfg(test)]
mod tests {
    #[test]
    fn what_went_is_said() {
        for c in ["chat", "chats", "open", "--plain"] {
            assert!(super::gone(c).is_some_and(|w| w.contains("askcat web")), "{c}");
        }
        assert!(super::gone("chat").unwrap().contains("askcat ask"));
        assert!(super::gone("ask").is_none() && super::gone("run").is_none() && super::gone("-c").is_none() && super::gone("").is_none());
    }
}
