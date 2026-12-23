//! Text chosen with the mouse in askcat's own screen, as Claude Code's screen lets one (the user, task 43): a drag selects (drawn
//! reversed), a double-click a word, and letting go copies it to the clipboard with OSC 52, the terminal's own way, which works over SSH
//! and in tmux (there with `set -g set-clipboard on`, tmux's default being `external`, which lets programs set it too). The wheel
//! still scrolls. Shift held: the terminal's own selection, as ever (terminals don't tell a program of a Shift-drag).
//!
//! Where: a line of the transcript (all of it, not only what's on the screen, so a selection scrolled away still copies) and a column
//! as the terminal counts them (a wide letter two).

use unicode_width::UnicodeWidthChar;

/// A point of the transcript: (its line, its column)
pub type At = (usize, usize);

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Sel {
    pub from: At,
    pub to: At,
}

impl Sel {
    /// (first, last) in reading order, the last one's column included
    pub fn span(&self) -> (At, At) {
        if self.from <= self.to {
            (self.from, self.to)
        } else {
            (self.to, self.from)
        }
    }

    /// The columns of a line it covers: [start, end)
    pub fn cols(&self, line: usize, width: usize) -> Option<(usize, usize)> {
        let (a, b) = self.span();
        if line < a.0 || line > b.0 {
            return None;
        }
        let start = if line == a.0 { a.1 } else { 0 };
        let end = if line == b.0 { b.1 + 1 } else { width };
        (end > start).then_some((start, end))
    }

    pub fn is_point(&self) -> bool {
        self.from == self.to
    }
}

/// The part of a line between two columns (a wide letter in if any of it is)
pub fn cut(line: &str, start: usize, end: usize) -> String {
    let (mut col, mut out) = (0, String::new());
    for ch in line.chars() {
        let w = ch.width().unwrap_or(0);
        if col + w.max(1) > start && col < end {
            out.push(ch);
        }
        col += w;
        if col >= end {
            break;
        }
    }
    out
}

/// What's selected, as text: each line's part, its blanks at the end left off
pub fn text(lines: &[String], sel: &Sel) -> String {
    let (a, b) = sel.span();
    let mut out = vec![];
    for (i, line) in lines.iter().enumerate().take(b.0 + 1).skip(a.0) {
        let (s, e) = sel.cols(i, usize::MAX).unwrap_or((0, 0));
        out.push(cut(line, s, e).trim_end().to_string());
    }
    out.join("\n")
}

/// The word at a column of a line: its first and last columns (None: a blank there)
pub fn word(line: &str, col: usize) -> Option<(usize, usize)> {
    let mut cells: Vec<(usize, char)> = vec![];
    let mut at = 0;
    for ch in line.chars() {
        cells.push((at, ch));
        at += ch.width().unwrap_or(0);
    }
    let i = cells.iter().rposition(|(c, _)| *c <= col)?;
    let part = |ch: char| ch.is_alphanumeric() || "_-./:@~%+#".contains(ch);
    if !part(cells[i].1) {
        return None;
    }
    let mut s = i;
    while s > 0 && part(cells[s - 1].1) {
        s -= 1;
    }
    let mut e = i;
    while e + 1 < cells.len() && part(cells[e + 1].1) {
        e += 1;
    }
    let last = cells[e].0 + cells[e].1.width().unwrap_or(1).max(1) - 1;
    Some((cells[s].0, last))
}

/// OSC 52: the terminal told to put this on the clipboard (tmux passes it on with set-clipboard on)
pub fn osc52(text: &str) -> String {
    format!("\x1b]52;c;{}\x07", base64(text.as_bytes()))
}

fn base64(b: &[u8]) -> String {
    const A: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::with_capacity(b.len().div_ceil(3) * 4);
    for c in b.chunks(3) {
        let n = (c[0] as u32) << 16 | (*c.get(1).unwrap_or(&0) as u32) << 8 | *c.get(2).unwrap_or(&0) as u32;
        for (i, shift) in [18, 12, 6, 0].into_iter().enumerate() {
            out.push(if i <= c.len() { A[(n >> shift & 63) as usize] as char } else { '=' });
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parts_words_and_the_clipboards_code() {
        assert_eq!(base64(b"hi"), "aGk=");
        assert_eq!(base64(b"hello world"), "aGVsbG8gd29ybGQ=");
        assert_eq!(osc52("hi"), "\x1b]52;c;aGk=\x07");
        assert_eq!(cut("a 한글 b", 2, 4), "한");
        assert_eq!(word("see https://x.example/y now", 8), Some((4, 22)));
        assert_eq!(word("two  spaces", 4), None);
        let lines = vec!["first line   ".to_string(), "second".to_string(), "third".to_string()];
        assert_eq!(text(&lines, &Sel { from: (2, 2), to: (0, 6) }), "line\nsecond\nthi", "upwards too, its blanks at the ends left off");
    }
}
