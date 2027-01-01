//! The askcat server's API, with the account's agent token (Authorization: Bearer)

use serde_json::{json, Value};
use std::time::Duration;

pub const VERSION: &str = env!("ASKCAT_VERSION");

pub struct Api {
    pub server: String,
    token: String,
    agent: ureq::Agent,
}

/// A new id, as askcat web makes them (a random UUID)
pub fn random_id() -> String {
    let mut b = [0u8; 16];
    getrandom::getrandom(&mut b).expect("no randomness from the system");
    b[6] = (b[6] & 0x0f) | 0x40;
    b[8] = (b[8] & 0x3f) | 0x80;
    let h: String = b.iter().map(|x| format!("{x:02x}")).collect();
    format!("{}-{}-{}-{}-{}", &h[0..8], &h[8..12], &h[12..16], &h[16..20], &h[20..32])
}

pub fn now_ms() -> f64 {
    std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_millis() as f64).unwrap_or(0.0)
}

/// A token for askcat by device login (RFC 8628's shape): a code shown (`show(code, link)`), typed and allowed on askcat-web, then the
/// token taken once it is
pub fn device_login(server: &str, name: &str, show: impl Fn(&str, &str)) -> Result<String, String> {
    let api = Api::new(server, "");
    let begun = Api::answer(api.agent.post(&api.url("/api/askcat/device")).send_json(json!({"name": name})))?;
    let device = begun["device_code"].as_str().ok_or("the server began no sign-in")?.to_string();
    let code = begun["user_code"].as_str().unwrap_or("").to_string();
    let mut wait = begun["interval"].as_u64().unwrap_or(3).max(1);
    let until = std::time::Instant::now() + Duration::from_secs(begun["expires_in"].as_u64().unwrap_or(600));
    show(&code, &device_link(std::env::var("ASKCAT_WEB").ok().as_deref(), &begun, &code));
    loop {
        if std::time::Instant::now() > until {
            return Err("the code expired: run `askcat login` again".into());
        }
        std::thread::sleep(Duration::from_secs(wait));
        match api.agent.post(&api.url("/api/askcat/device/token")).send_json(json!({"device_code": device})) {
            Ok(r) => {
                let v: Value = r.into_json().map_err(|e| e.to_string())?;
                return v["token"].as_str().map(String::from).ok_or_else(|| "the server gave no token".into());
            }
            Err(ureq::Error::Status(400, r)) => match r.into_json::<Value>().ok().and_then(|v| v["detail"].as_str().map(String::from)).as_deref() {
                Some("authorization_pending") => {}
                Some("slow_down") => wait += 2,
                Some("access_denied") => return Err("not allowed on askcat".into()),
                Some("expired_token") => return Err("the code expired: run `askcat login` again".into()),
                other => return Err(format!("the server said: {}", other.unwrap_or("400"))),
            },
            Err(e) => return Err(Api::answer(Err(e)).err().unwrap_or_default()),
        }
    }
}

/// Where the person types the code: ASKCAT_WEB if set; else the address the server gives (its own site's askcat, RFC 8628's
/// verification_uri_complete, http(s) only); else askcat.ghyeok.com (a server from before it said)
pub fn device_link(env_web: Option<&str>, begun: &Value, code: &str) -> String {
    let typed = code.replace('-', "");
    if let Some(web) = env_web.map(str::trim).filter(|w| !w.is_empty()) {
        return format!("{}/#device/{typed}", web.trim_end_matches('/'));
    }
    let given = begun["verification_uri_complete"].as_str().unwrap_or("").trim();
    if (given.starts_with("https://") || given.starts_with("http://")) && !given.chars().any(|c| c.is_whitespace() || c.is_control()) {
        return given.to_string();
    }
    format!("https://askcat.ghyeok.com/#device/{typed}")
}

/// A token for askcat made by signing in with the account's password (and its two-step code, if it has one), as the server's own page
/// does: the browser-like sign-in is ended at once, and only the token is kept. `code`: asked for the two-step code when it's wanted.
/// (A token made this way holds none of the account's own provider keys: those are opened only in a browser, with the vault.)
pub fn token_by_password(server: &str, username: &str, password: &str, name: &str, code: impl Fn() -> String) -> Result<String, String> {
    let agent = ureq::AgentBuilder::new().timeout_connect(Duration::from_secs(15)).timeout_read(Duration::from_secs(60)).user_agent(&format!("askcat-cli/{VERSION}")).build();
    let url = |p: &str| format!("{}{p}", server.trim_end_matches('/'));
    let cookie_of = |r: &ureq::Response| -> Option<String> {
        r.all("set-cookie").iter().find_map(|c| c.split(';').next().filter(|kv| kv.starts_with("corecat_session=") && kv.len() > "corecat_session=".len()).map(String::from))
    };
    let resp = agent.post(&url("/api/core/login")).send_json(json!({"username": username, "password": password, "keep": false}));
    let resp = match resp {
        Ok(r) => r,
        Err(e) => return Err(Api::answer(Err(e)).err().unwrap_or_default()),
    };
    let mut cookie = cookie_of(&resp);
    let got: Value = resp.into_json().unwrap_or(Value::Null);
    if got["need"].as_str() == Some("code") {
        let ticket = got["ticket"].as_str().unwrap_or("").to_string();
        let r = agent.post(&url("/api/core/login/code")).send_json(json!({"ticket": ticket, "code": code().trim()}));
        match r {
            Ok(r) => cookie = cookie_of(&r),
            Err(e) => return Err(Api::answer(Err(e)).err().unwrap_or_default()),
        }
    }
    let cookie = cookie.ok_or("the server signed in, but gave no session")?;
    let made = Api::answer(agent.post(&url("/api/askcat/tokens")).set("Cookie", &cookie).send_json(json!({"name": name})));
    let _ = agent.post(&url("/api/core/logout")).set("Cookie", &cookie).send_json(json!({})); // (the sign-in itself: not kept)
    made?["token"].as_str().map(String::from).ok_or_else(|| "the server made no token".into())
}

impl Api {
    pub fn new(server: &str, token: &str) -> Api {
        let agent = ureq::AgentBuilder::new()
            .timeout_connect(Duration::from_secs(15))
            .timeout_read(Duration::from_secs(120))
            .user_agent(&format!("askcat-cli/{VERSION}"))
            .build();
        Api { server: server.trim_end_matches('/').to_string(), token: token.to_string(), agent }
    }

    /// For what's done after OpenCode's run (sync.rs): short waits, so a server that's away keeps no one waiting long
    pub fn quick(server: &str, token: &str) -> Api {
        let agent = ureq::AgentBuilder::new()
            .timeout_connect(Duration::from_secs(5))
            .timeout_read(Duration::from_secs(30))
            .user_agent(&format!("askcat-cli/{VERSION}"))
            .build();
        Api { server: server.trim_end_matches('/').to_string(), token: token.to_string(), agent }
    }

    fn url(&self, path: &str) -> String {
        format!("{}{}", self.server, path)
    }

    fn answer(r: Result<ureq::Response, ureq::Error>) -> Result<Value, String> {
        match r {
            Ok(resp) => resp.into_json::<Value>().map_err(|e| format!("the server's answer could not be read: {e}")),
            Err(ureq::Error::Status(401, resp)) => {
                let why = resp.into_json::<Value>().ok().and_then(|v| v["detail"].as_str().map(String::from)).unwrap_or_default();
                Err(if why.contains("wrong") || why.contains("start again") { why } else { "the server did not take the token (ended, or expired): sign in again with `askcat login`".into() })
            }
            Err(ureq::Error::Status(code, resp)) => {
                let why = resp.into_json::<Value>().ok().and_then(|v| {
                    v.get("detail").and_then(|d| d.as_str().map(String::from)).or_else(|| v.pointer("/error/message").and_then(Value::as_str).map(String::from))
                });
                Err(match why {
                    Some(w) => format!("the server said {code}: {w}"),
                    None => format!("the server said {code}"),
                })
            }
            Err(ureq::Error::Transport(t)) => Err(format!("the server could not be reached: {t}")),
        }
    }

    fn auth(&self, r: ureq::Request) -> ureq::Request {
        r.set("Authorization", &format!("Bearer {}", self.token))
    }

    pub fn get(&self, path: &str) -> Result<Value, String> {
        Self::answer(self.auth(self.agent.get(&self.url(path))).call())
    }

    pub fn post(&self, path: &str, body: &Value) -> Result<Value, String> {
        Self::answer(self.auth(self.agent.post(&self.url(path))).send_json(body.clone()))
    }

    /// Changes to the account's chats, as askcat web sends them (corecat's sync): each kept once, by its id (`askcat ask`)
    pub fn changes(&self, ops: Vec<(String, Value)>) -> Result<Value, String> {
        let ops: Vec<Value> = ops.into_iter().map(|(id, body)| json!({"id": id, "body": body})).collect();
        self.post("/api/askcat/sync/ops", &json!({"device": "askcat-cli", "ops": ops}))
    }

    pub fn put(&self, path: &str, body: &Value) -> Result<Value, String> {
        Self::answer(self.auth(self.agent.put(&self.url(path))).send_json(body))
    }

    pub fn delete(&self, path: &str) -> Result<Value, String> {
        Self::answer(self.auth(self.agent.delete(&self.url(path))).call())
    }

    // ---------- the account ----------
    pub fn me(&self) -> Result<Value, String> {
        self.get("/api/core/me")
    }

    /// The models the account may chat with: '<source>/<model>' (no picture makers, none offline)
    pub fn models(&self) -> Result<Vec<Value>, String> {
        let got = self.get("/api/askcat/v1/models")?;
        Ok(got["data"].as_array().cloned().unwrap_or_default().into_iter().filter(|m| !m["image"].as_bool().unwrap_or(false) && !m["offline"].as_bool().unwrap_or(false)).collect())
    }

}

/// A line read from the terminal (None: the end of input)
pub fn read_line() -> Option<String> {
    let mut s = String::new();
    match std::io::stdin().read_line(&mut s) {
        Ok(0) | Err(_) => None,
        Ok(_) => Some(s.trim_end_matches(['\n', '\r']).to_string()),
    }
}

#[cfg(test)]
mod tests {
    use super::device_link;
    use serde_json::json;

    #[test]
    fn device_link_chosen() {
        let own = json!({"verification_uri_complete": "https://askcat.example.org/#device/ABCDEFGH"});
        assert_eq!(device_link(None, &own, "ABCD-EFGH"), "https://askcat.example.org/#device/ABCDEFGH");
        assert_eq!(device_link(Some("https://mine.test/"), &own, "ABCD-EFGH"), "https://mine.test/#device/ABCDEFGH");
        assert_eq!(device_link(Some(" "), &own, "ABCD-EFGH"), "https://askcat.example.org/#device/ABCDEFGH");
        assert_eq!(device_link(None, &json!({}), "ABCD-EFGH"), "https://askcat.ghyeok.com/#device/ABCDEFGH");
        assert_eq!(device_link(None, &json!({"verification_uri_complete": "javascript:alert(1)"}), "ABCD-EFGH"), "https://askcat.ghyeok.com/#device/ABCDEFGH");
        assert_eq!(device_link(None, &json!({"verification_uri_complete": "https://a b"}), "ABCD-EFGH"), "https://askcat.ghyeok.com/#device/ABCDEFGH");
    }
}
