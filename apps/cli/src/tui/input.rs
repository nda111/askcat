//! The message box: lines of text and a cursor, the history of what was sent (↑/↓), long pastes kept whole behind a short mark, and
//! what's being completed (a /command, an @file)

use std::path::{Path, PathBuf};

/// A paste this long (characters, or lines) is shown as a mark, and sent whole
const LONG_PASTE: usize = 800;
const LONG_PASTE_LINES: usize = 8;

#[derive(Default, Debug, Clone)]
pub struct Input {
    pub lines: Vec<String>,
    /// the cursor: its line, and where in it (in chars)
    pub row: usize,
    pub col: usize,
    pub history: Vec<String>,
    at: Option<usize>,
    draft: Option<Vec<String>>,
    /// the long pastes, by their mark's number
    pastes: Vec<String>,
}

impl Input {
    pub fn new() -> Input {
        Input { lines: vec![String::new()], ..Default::default() }
    }

    pub fn text(&self) -> String {
        self.lines.join("\n")
    }

    pub fn is_empty(&self) -> bool {
        self.lines.iter().all(|l| l.is_empty())
    }

    pub fn set(&mut self, text: &str) {
        self.lines = text.split('\n').map(String::from).collect();
        if self.lines.is_empty() {
            self.lines.push(String::new());
        }
        self.row = self.lines.len() - 1;
        self.col = self.lines[self.row].chars().count();
    }

    pub fn clear(&mut self) {
        self.set("");
        self.pastes.clear();
        self.at = None;
        self.draft = None;
    }

    fn byte(&self) -> usize {
        let l = &self.lines[self.row];
        l.char_indices().nth(self.col).map(|(i, _)| i).unwrap_or(l.len())
    }

    pub fn insert(&mut self, ch: char) {
        if ch == '\n' {
            return self.newline();
        }
        let b = self.byte();
        self.lines[self.row].insert(b, ch);
        self.col += 1;
    }

    pub fn insert_str(&mut self, s: &str) {
        for ch in s.chars() {
            if ch != '\r' {
                self.insert(if ch == '\t' { ' ' } else { ch });
            }
        }
    }

    /// Pasted text: as it is, or a long one as a mark ([paste #n: … lines]) sent whole
    pub fn paste(&mut self, s: &str) {
        let s = s.replace("\r\n", "\n").replace('\r', "\n");
        if s.chars().count() >= LONG_PASTE || s.lines().count() >= LONG_PASTE_LINES {
            self.pastes.push(s.clone());
            let mark = format!("[paste #{}: {} lines]", self.pastes.len(), s.lines().count());
            self.insert_str(&mark);
        } else {
            self.insert_str(&s);
        }
    }

    /// What's sent: the text with each paste's mark put back as the paste
    pub fn expanded(&self) -> String {
        let mut t = self.text();
        for (i, p) in self.pastes.iter().enumerate() {
            let n = p.lines().count();
            t = t.replacen(&format!("[paste #{}: {n} lines]", i + 1), p, 1);
        }
        t
    }

    pub fn newline(&mut self) {
        let b = self.byte();
        let rest = self.lines[self.row].split_off(b);
        self.lines.insert(self.row + 1, rest);
        self.row += 1;
        self.col = 0;
    }

    pub fn backspace(&mut self) {
        if self.col > 0 {
            self.col -= 1;
            let b = self.byte();
            self.lines[self.row].remove(b);
        } else if self.row > 0 {
            let line = self.lines.remove(self.row);
            self.row -= 1;
            self.col = self.lines[self.row].chars().count();
            self.lines[self.row].push_str(&line);
        }
    }

    pub fn delete(&mut self) {
        let n = self.lines[self.row].chars().count();
        if self.col < n {
            let b = self.byte();
            self.lines[self.row].remove(b);
        } else if self.row + 1 < self.lines.len() {
            let next = self.lines.remove(self.row + 1);
            self.lines[self.row].push_str(&next);
        }
    }

    /// The word before the cursor taken out (Ctrl+W)
    pub fn delete_word(&mut self) {
        while self.col > 0 && self.lines[self.row].chars().nth(self.col - 1).is_some_and(char::is_whitespace) {
            self.backspace();
        }
        while self.col > 0 && self.lines[self.row].chars().nth(self.col - 1).is_some_and(|c| !c.is_whitespace()) {
            self.backspace();
        }
    }

    /// The line up to the cursor taken out (Ctrl+U)
    pub fn delete_to_start(&mut self) {
        let b = self.byte();
        self.lines[self.row].replace_range(..b, "");
        self.col = 0;
    }

    pub fn left(&mut self) {
        if self.col > 0 {
            self.col -= 1;
        } else if self.row > 0 {
            self.row -= 1;
            self.col = self.lines[self.row].chars().count();
        }
    }

    pub fn right(&mut self) {
        if self.col < self.lines[self.row].chars().count() {
            self.col += 1;
        } else if self.row + 1 < self.lines.len() {
            self.row += 1;
            self.col = 0;
        }
    }

    pub fn home(&mut self) {
        self.col = 0;
    }

    pub fn end(&mut self) {
        self.col = self.lines[self.row].chars().count();
    }

    /// ↑: the line above; on the first line, what was sent before
    pub fn up(&mut self) {
        if self.row > 0 {
            self.row -= 1;
            self.col = self.col.min(self.lines[self.row].chars().count());
            return;
        }
        if self.history.is_empty() {
            return;
        }
        let at = match self.at {
            None => {
                self.draft = Some(self.lines.clone());
                self.history.len() - 1
            }
            Some(0) => return,
            Some(i) => i - 1,
        };
        self.at = Some(at);
        let h = self.history[at].clone();
        self.set(&h);
        self.row = 0;
        self.col = self.col.min(self.lines[0].chars().count());
    }

    /// ↓: the line below; on the last, what was sent after (and at the end, what was being written)
    pub fn down(&mut self) {
        if self.row + 1 < self.lines.len() {
            self.row += 1;
            self.col = self.col.min(self.lines[self.row].chars().count());
            return;
        }
        let Some(i) = self.at else { return };
        if i + 1 < self.history.len() {
            self.at = Some(i + 1);
            let h = self.history[i + 1].clone();
            self.set(&h);
        } else {
            self.at = None;
            let d = self.draft.take().unwrap_or_else(|| vec![String::new()]);
            self.set(&d.join("\n"));
        }
    }

    /// What was sent, kept for ↑ (not twice in a row)
    pub fn remember(&mut self, text: &str) {
        if !text.trim().is_empty() && self.history.last().map(String::as_str) != Some(text) {
            self.history.push(text.to_string());
            if self.history.len() > 500 {
                self.history.remove(0);
            }
        }
        self.at = None;
        self.draft = None;
    }

    /// The word the cursor is at the end of (for completion): (where it begins, in chars, and the word)
    pub fn word(&self) -> (usize, String) {
        let line: Vec<char> = self.lines[self.row].chars().collect();
        let mut s = self.col;
        while s > 0 && !line[s - 1].is_whitespace() {
            s -= 1;
        }
        (s, line[s..self.col].iter().collect())
    }

    /// The word the cursor is at the end of put in place of another
    pub fn replace_word(&mut self, with: &str) {
        let (s, _) = self.word();
        let line: Vec<char> = self.lines[self.row].chars().collect();
        let after: String = line[self.col..].iter().collect();
        let before: String = line[..s].iter().collect();
        self.lines[self.row] = format!("{before}{with}{after}");
        self.col = s + with.chars().count();
    }
}

/// The paths an `@word` may be completed to: what's in its folder that begins as it does (folders end with /), at most `most`
pub fn paths(word: &str, base: &Path, most: usize) -> Vec<String> {
    let w = word.strip_prefix('@').unwrap_or(word);
    let (dir, start) = match w.rfind('/') {
        Some(i) => (&w[..=i], &w[i + 1..]),
        None => ("", w),
    };
    let expanded = if let Some(rest) = dir.strip_prefix("~/") {
        std::env::var_os("HOME").map(PathBuf::from).unwrap_or_default().join(rest)
    } else if dir.starts_with('/') {
        PathBuf::from(dir)
    } else {
        base.join(dir)
    };
    let Ok(rd) = std::fs::read_dir(if dir.is_empty() { base.to_path_buf() } else { expanded }) else {
        return vec![];
    };
    let mut out: Vec<String> = rd
        .filter_map(|e| e.ok())
        .filter_map(|e| {
            let name = e.file_name().to_string_lossy().into_owned();
            if !name.starts_with(start) || (name.starts_with('.') && !start.starts_with('.')) {
                return None;
            }
            let is_dir = e.file_type().map(|t| t.is_dir()).unwrap_or(false);
            Some(format!("@{dir}{name}{}", if is_dir { "/" } else { "" }))
        })
        .collect();
    out.sort();
    out.truncate(most);
    out
}

/// The files named by `@path` words that are files: taken out of the text, to be attached
pub fn take_files(text: &str, base: &Path) -> (String, Vec<PathBuf>) {
    let mut files = vec![];
    let mut kept = vec![];
    for line in text.split('\n') {
        let mut words = vec![];
        for w in line.split(' ') {
            if let Some(p) = w.strip_prefix('@').filter(|p| !p.is_empty()) {
                let path = if let Some(rest) = p.strip_prefix("~/") { std::env::var_os("HOME").map(PathBuf::from).unwrap_or_default().join(rest) } else { base.join(p) };
                if path.is_file() {
                    files.push(path);
                    continue;
                }
            }
            words.push(w);
        }
        kept.push(words.join(" "));
    }
    (kept.join("\n").trim().to_string(), files)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn edits_lines_and_history() {
        let mut i = Input::new();
        i.insert_str("hello");
        i.newline();
        i.insert_str("world");
        assert_eq!(i.text(), "hello\nworld");
        i.backspace();
        i.left();
        i.left();
        i.delete();
        assert_eq!(i.text(), "hello\nwol");
        i.remember("first");
        i.remember("second");
        i.clear();
        i.insert_str("draft");
        i.up();
        assert_eq!(i.text(), "second");
        i.up();
        assert_eq!(i.text(), "first");
        i.down();
        i.down();
        assert_eq!(i.text(), "draft");
        i.delete_word();
        assert_eq!(i.text(), "");
    }
    #[test]
    fn long_pastes_are_marked_and_sent_whole() {
        let mut i = Input::new();
        i.insert_str("see ");
        let long = (0..20).map(|n| format!("line {n}")).collect::<Vec<_>>().join("\n");
        i.paste(&long);
        assert_eq!(i.text(), "see [paste #1: 20 lines]");
        assert_eq!(i.expanded(), format!("see {long}"));
        i.clear();
        i.paste("a\r\nb");
        assert_eq!(i.text(), "a\nb");
    }
    #[test]
    fn at_files() {
        let dir = std::env::temp_dir().join(format!("askcat-at-{}", std::process::id()));
        std::fs::create_dir_all(dir.join("sub")).unwrap();
        std::fs::write(dir.join("notes.md"), "x").unwrap();
        std::fs::write(dir.join("sub/a.txt"), "x").unwrap();
        assert_eq!(paths("@no", &dir, 10), ["@notes.md"]);
        assert_eq!(paths("@s", &dir, 10), ["@sub/"]);
        assert_eq!(paths("@sub/", &dir, 10), ["@sub/a.txt"]);
        let (t, f) = take_files("read @notes.md and @gone.md", &dir);
        assert_eq!(t, "read and @gone.md");
        assert_eq!(f, [dir.join("notes.md")]);
        let mut i = Input::new();
        i.insert_str("look at @no");
        assert_eq!(i.word(), (8, "@no".to_string()));
        i.replace_word("@notes.md");
        assert_eq!(i.text(), "look at @notes.md");
        let _ = std::fs::remove_dir_all(&dir);
    }
}
