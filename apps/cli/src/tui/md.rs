//! Markdown drawn for the terminal: headings, emphasis, lists, quotes, tables, links, rules, and code blocks coloured by syntect.
//! Only the terminal's own colours are used (its 16, by number: they follow its theme), never a background, so it reads the same on
//! light and dark terminals, over SSH and in tmux. With NO_COLOR, only bold, italic, underline and dim.

use pulldown_cmark::{CodeBlockKind, Event, HeadingLevel, Options, Parser, Tag, TagEnd};
use ratatui::style::{Color, Modifier, Style};
use ratatui::text::{Line, Span};
use std::sync::OnceLock;
use unicode_width::{UnicodeWidthChar, UnicodeWidthStr};

/// The styles the screen uses, by what they are (colours, or none with NO_COLOR)
#[derive(Clone, Copy, Debug)]
pub struct Theme {
    pub colour: bool,
}

impl Theme {
    pub fn from_env() -> Theme {
        Theme { colour: crate::chat::no_color_unset() }
    }
    pub fn fg(&self, c: Color) -> Style {
        if self.colour { Style::default().fg(c) } else { Style::default() }
    }
    pub fn dim(&self) -> Style {
        Style::default().add_modifier(Modifier::DIM)
    }
    pub fn accent(&self) -> Style {
        self.fg(Color::Blue)
    }
    pub fn code(&self) -> Style {
        self.fg(Color::Cyan)
    }
    pub fn bad(&self) -> Style {
        self.fg(Color::Red)
    }
    pub fn good(&self) -> Style {
        self.fg(Color::Green)
    }
    pub fn warn(&self) -> Style {
        self.fg(Color::Yellow)
    }
}

fn width_of(spans: &[Span]) -> usize {
    spans.iter().map(|s| s.content.width()).sum()
}

/// Lines being laid out at a width: words wrapped (a CJK letter is a word of its own), each line begun with a prefix
pub struct Wrap {
    width: usize,
    pub lines: Vec<Line<'static>>,
    cur: Vec<Span<'static>>,
    cur_w: usize,
    /// the prefix's width on the line being filled: nothing of the text is on it yet while cur_w is this
    lead: usize,
    first: Vec<Span<'static>>,
    rest: Vec<Span<'static>>,
    fresh: bool,
    open: bool,
}

impl Wrap {
    pub fn new(width: usize) -> Wrap {
        Wrap { width: width.max(8), lines: vec![], cur: vec![], cur_w: 0, lead: 0, first: vec![], rest: vec![], fresh: true, open: false }
    }

    /// What the next lines begin with: `first` for the first of them, `rest` after
    pub fn prefix(&mut self, first: Vec<Span<'static>>, rest: Vec<Span<'static>>) {
        self.first = first;
        self.rest = rest;
        self.fresh = true;
    }

    fn start(&mut self) {
        if !self.open {
            let p = if self.fresh { self.first.clone() } else { self.rest.clone() };
            self.fresh = false;
            self.cur_w = width_of(&p);
            self.lead = self.cur_w;
            self.cur = p;
            self.open = true;
        }
    }

    fn push_piece(&mut self, s: &str, st: Style) {
        if let Some(last) = self.cur.last_mut() {
            if last.style == st && self.cur_w > self.lead {
                last.content.to_mut().push_str(s);
                return;
            }
        }
        self.cur.push(Span::styled(s.to_string(), st));
    }

    /// Words, wrapped where they don't fit
    pub fn text(&mut self, s: &str, st: Style) {
        for word in tokens(s) {
            if word == "\n" {
                self.end();
                continue;
            }
            self.start();
            let w = word.width();
            if word.chars().all(char::is_whitespace) {
                if self.cur_w > self.lead && self.cur_w + w <= self.width {
                    self.push_piece(word, st);
                    self.cur_w += w;
                }
                continue;
            }
            if self.cur_w + w > self.width && self.cur_w > self.lead {
                self.break_line();
                self.start();
            }
            if w > self.width.saturating_sub(self.cur_w) {
                // (a word longer than the line: cut where it must be)
                for ch in word.chars() {
                    let cw = ch.width().unwrap_or(0);
                    if self.cur_w + cw > self.width && self.cur_w > self.lead {
                        self.break_line();
                        self.start();
                    }
                    let mut b = [0u8; 4];
                    self.push_piece(ch.encode_utf8(&mut b), st);
                    self.cur_w += cw;
                }
            } else {
                self.push_piece(word, st);
                self.cur_w += w;
            }
        }
    }

    /// A line put as it is (no wrapping inside it): a code line, a table row
    pub fn raw(&mut self, spans: Vec<Span<'static>>) {
        self.end();
        self.lines.push(Line::from(spans));
    }

    fn break_line(&mut self) {
        // (the spaces at the end of a wrapped line dropped)
        while let Some(last) = self.cur.last() {
            let trimmed = last.content.trim_end().to_string();
            if trimmed.is_empty() && self.cur.len() > 1 {
                self.cur.pop();
                continue;
            }
            if !trimmed.is_empty() {
                self.cur.last_mut().unwrap().content = trimmed.into();
            }
            break;
        }
        self.lines.push(Line::from(std::mem::take(&mut self.cur)));
        self.cur_w = 0;
        self.open = false;
    }

    /// The line ended (if anything is on it)
    pub fn end(&mut self) {
        if self.open {
            if self.cur_w > self.lead {
                self.break_line();
            } else {
                self.cur.clear();
                self.open = false;
                self.fresh = self.fresh || self.lines.is_empty();
            }
        }
    }

    /// A blank line after a block (never two)
    pub fn blank(&mut self) {
        self.end();
        if self.lines.last().is_some_and(|l| !l.spans.is_empty()) {
            self.lines.push(Line::default());
        }
    }
}

/// Words and the spaces between them; each CJK (wide) letter on its own, so lines may break between them
fn tokens(s: &str) -> Vec<&str> {
    let mut out = vec![];
    let mut start = 0;
    let mut kind = 0u8; // 1 word, 2 space
    for (i, ch) in s.char_indices() {
        if ch == '\n' || ch.width().unwrap_or(0) > 1 {
            if i > start {
                out.push(&s[start..i]);
            }
            out.push(if ch == '\n' { "\n" } else { &s[i..i + ch.len_utf8()] });
            start = i + ch.len_utf8();
            kind = 0;
            continue;
        }
        let k = if ch.is_whitespace() { 2 } else { 1 };
        if kind != 0 && k != kind && i > start {
            out.push(&s[start..i]);
            start = i;
        }
        kind = k;
    }
    if start < s.len() {
        out.push(&s[start..]);
    }
    out
}

// ---------- code, coloured ----------
struct Syntax {
    set: syntect::parsing::SyntaxSet,
    theme: syntect::highlighting::Theme,
}

/// The terminal's colour `n` (0–15), kept in a syntect colour: alpha 0 marks it (as bat's "ansi" theme does)
fn ansi(n: u8) -> syntect::highlighting::Color {
    syntect::highlighting::Color { r: n, g: 0, b: 0, a: 0 }
}

fn syntax() -> &'static Syntax {
    static S: OnceLock<Syntax> = OnceLock::new();
    S.get_or_init(|| {
        use std::str::FromStr;
        use syntect::highlighting::{FontStyle, ScopeSelectors, StyleModifier, Theme, ThemeItem, ThemeSettings};
        let item = |scope: &str, fg: Option<u8>, font: Option<FontStyle>| ThemeItem {
            scope: ScopeSelectors::from_str(scope).unwrap(),
            style: StyleModifier { foreground: fg.map(ansi), background: None, font_style: font },
        };
        let theme = Theme {
            name: Some("terminal".into()),
            author: None,
            // (the text's own colour: alpha 1, not a colour of the terminal's: drawn in its default)
            settings: ThemeSettings { foreground: Some(syntect::highlighting::Color { r: 0, g: 0, b: 0, a: 1 }), ..Default::default() },
            scopes: vec![
                item("comment, punctuation.definition.comment", None, Some(FontStyle::ITALIC)),
                item("string, punctuation.definition.string", Some(2), None),
                item("constant.numeric, constant.language, constant.character", Some(3), None),
                item("keyword, storage, keyword.operator.word", Some(5), None),
                item("entity.name.function, support.function, variable.function", Some(4), None),
                item("entity.name.type, entity.name.class, support.type, support.class, storage.type", Some(6), None),
                item("entity.name.tag", Some(4), None),
                item("entity.other.attribute-name", Some(3), None),
                item("markup.heading", Some(4), Some(FontStyle::BOLD)),
                item("markup.inserted", Some(2), None),
                item("markup.deleted", Some(1), None),
                item("invalid", Some(1), None),
            ],
        };
        Syntax { set: syntect::parsing::SyntaxSet::load_defaults_newlines(), theme }
    })
}

/// A code block's lines, coloured as its language is (none known: as they are)
pub fn code_lines(code: &str, lang: &str, th: &Theme) -> Vec<Vec<Span<'static>>> {
    let plain = || code.lines().map(|l| vec![Span::styled(l.replace('\t', "    "), th.code())]).collect();
    if !th.colour || code.len() > 200_000 {
        return plain();
    }
    let sx = syntax();
    let lang = lang.split([' ', ',', '{']).next().unwrap_or("").trim();
    let Some(syn) = (if lang.is_empty() { None } else { sx.set.find_syntax_by_token(lang) }) else {
        return plain();
    };
    let mut h = syntect::easy::HighlightLines::new(syn, &sx.theme);
    let mut out = vec![];
    for line in syntect::util::LinesWithEndings::from(code) {
        let Ok(parts) = h.highlight_line(line, &sx.set) else {
            return plain();
        };
        let spans = parts
            .into_iter()
            .map(|(s, piece)| {
                let mut st = Style::default();
                if s.foreground.a == 0 {
                    st = st.fg(Color::Indexed(s.foreground.r));
                }
                if s.font_style.contains(syntect::highlighting::FontStyle::BOLD) {
                    st = st.add_modifier(Modifier::BOLD);
                }
                if s.font_style.contains(syntect::highlighting::FontStyle::ITALIC) {
                    st = st.add_modifier(Modifier::ITALIC | Modifier::DIM);
                }
                Span::styled(piece.trim_end_matches(['\n', '\r']).replace('\t', "    "), st)
            })
            .filter(|s| !s.content.is_empty())
            .collect();
        out.push(spans);
    }
    out
}

// ---------- Markdown ----------
fn quote_bar(quote: usize) -> Vec<Span<'static>> {
    if quote > 0 { vec![Span::styled("│ ".repeat(quote), Style::default().add_modifier(Modifier::DIM))] } else { vec![] }
}

/// Markdown laid out at `width` columns
pub fn render(text: &str, width: usize, th: &Theme) -> Vec<Line<'static>> {
    let width = width.max(8);
    let mut w = Wrap::new(width);
    let opts = Options::ENABLE_TABLES | Options::ENABLE_STRIKETHROUGH | Options::ENABLE_TASKLISTS;
    let mut styles: Vec<Style> = vec![Style::default()];
    let mut lists: Vec<Option<u64>> = vec![];
    let mut indent: Vec<usize> = vec![]; // (each list item's marker width: what its own lines after the first are indented by)
    let mut quote = 0usize;
    let mut code: Option<(String, String)> = None; // (language, text)
    let mut link: Vec<String> = vec![];
    let mut table: Option<Table> = None;
    let lead = |quote: usize, indent: &[usize]| -> Vec<Span<'static>> {
        let mut p = quote_bar(quote);
        let n: usize = indent.iter().sum();
        if n > 0 {
            p.push(Span::raw(" ".repeat(n)));
        }
        p
    };
    for ev in Parser::new_ext(text, opts) {
        if let Some(t) = table.as_mut() {
            match ev {
                Event::End(TagEnd::Table) => {
                    let t = table.take().unwrap();
                    for row in t.lines(width, th) {
                        w.raw(row);
                    }
                    w.blank();
                }
                Event::Start(Tag::TableHead) | Event::Start(Tag::TableRow) => t.rows.push(vec![]),
                Event::Start(Tag::TableCell) => {
                    if let Some(r) = t.rows.last_mut() {
                        r.push(String::new())
                    }
                }
                Event::End(TagEnd::TableHead) => t.head = true,
                Event::Text(s) | Event::Code(s) => {
                    if let Some(c) = t.rows.last_mut().and_then(|r| r.last_mut()) {
                        c.push_str(&s)
                    }
                }
                Event::SoftBreak | Event::HardBreak => {
                    if let Some(c) = t.rows.last_mut().and_then(|r| r.last_mut()) {
                        c.push(' ')
                    }
                }
                _ => {}
            }
            continue;
        }
        let st = *styles.last().unwrap();
        match ev {
            Event::Start(tag) => match tag {
                Tag::Paragraph => {
                    if !w.open {
                        let p = lead(quote, &indent);
                        w.prefix(p.clone(), p);
                    }
                }
                Tag::Heading { level, .. } => {
                    w.blank();
                    let p = lead(quote, &indent);
                    w.prefix(p.clone(), p);
                    styles.push(match level {
                        HeadingLevel::H1 => th.accent().add_modifier(Modifier::BOLD | Modifier::UNDERLINED),
                        HeadingLevel::H2 => th.accent().add_modifier(Modifier::BOLD),
                        _ => Style::default().add_modifier(Modifier::BOLD),
                    });
                }
                Tag::BlockQuote(_) => {
                    w.end();
                    quote += 1;
                    let p = lead(quote, &indent);
                    w.prefix(p.clone(), p);
                    styles.push(st.add_modifier(Modifier::ITALIC));
                }
                Tag::CodeBlock(kind) => {
                    w.end();
                    code = Some((
                        match kind {
                            CodeBlockKind::Fenced(l) => l.to_string(),
                            CodeBlockKind::Indented => String::new(),
                        },
                        String::new(),
                    ));
                }
                Tag::List(start) => {
                    w.end();
                    lists.push(start);
                }
                Tag::Item => {
                    w.end();
                    let depth = lists.len();
                    let mark = match lists.last_mut().and_then(|l| l.as_mut()) {
                        Some(n) => {
                            let m = format!("{n}. ");
                            *n += 1;
                            m
                        }
                        None => (if depth % 2 == 1 { "• " } else { "◦ " }).to_string(),
                    };
                    let mut first = lead(quote, &indent);
                    first.push(Span::raw("  "));
                    first.push(Span::styled(mark.clone(), th.accent()));
                    indent.push(2 + mark.width());
                    let rest = lead(quote, &indent);
                    w.prefix(first, rest);
                }
                Tag::Emphasis => styles.push(st.add_modifier(Modifier::ITALIC)),
                Tag::Strong => styles.push(st.add_modifier(Modifier::BOLD)),
                Tag::Strikethrough => styles.push(st.add_modifier(Modifier::CROSSED_OUT)),
                Tag::Link { dest_url, .. } => {
                    link.push(dest_url.to_string());
                    styles.push(th.accent().add_modifier(Modifier::UNDERLINED));
                }
                Tag::Image { dest_url, .. } => {
                    w.text("[picture: ", th.dim());
                    link.push(dest_url.to_string());
                    styles.push(th.dim());
                }
                Tag::Table(_) => {
                    w.end();
                    table = Some(Table::default());
                }
                _ => {}
            },
            Event::End(tag) => match tag {
                TagEnd::Paragraph => {
                    if lists.is_empty() {
                        w.blank()
                    } else {
                        w.end()
                    }
                }
                TagEnd::Heading(_) => {
                    styles.pop();
                    w.blank();
                }
                TagEnd::BlockQuote(_) => {
                    styles.pop();
                    w.end();
                    quote = quote.saturating_sub(1);
                    let p = lead(quote, &indent);
                    w.prefix(p.clone(), p);
                }
                TagEnd::CodeBlock => {
                    if let Some((lang, body)) = code.take() {
                        let label = if lang.is_empty() { String::new() } else { format!(" {lang} ") };
                        w.raw([lead(quote, &indent), vec![Span::styled(format!("╭─{label}"), th.dim())]].concat());
                        for line in code_lines(&body, &lang, th) {
                            w.raw([lead(quote, &indent), vec![Span::styled("│ ", th.dim())], line].concat());
                        }
                        w.raw([lead(quote, &indent), vec![Span::styled("╰─", th.dim())]].concat());
                        if lists.is_empty() {
                            w.blank();
                        }
                    }
                }
                TagEnd::List(_) => {
                    lists.pop();
                    w.end();
                    if lists.is_empty() {
                        w.blank();
                    }
                }
                TagEnd::Item => {
                    w.end();
                    indent.pop();
                }
                TagEnd::Emphasis | TagEnd::Strong | TagEnd::Strikethrough => {
                    styles.pop();
                }
                TagEnd::Link => {
                    styles.pop();
                    if let Some(u) = link.pop() {
                        if !u.is_empty() && !u.starts_with('#') {
                            w.text(&format!(" ({u})"), th.dim());
                        }
                    }
                }
                TagEnd::Image => {
                    styles.pop();
                    link.pop();
                    w.text("]", th.dim());
                }
                _ => {}
            },
            Event::Text(s) => match code.as_mut() {
                Some((_, body)) => body.push_str(&s),
                None => w.text(&s, st),
            },
            Event::Code(s) => w.text(&s, th.code()),
            Event::SoftBreak => w.text(" ", st),
            Event::HardBreak => w.end(),
            Event::Rule => {
                w.raw(vec![Span::styled("─".repeat(width.min(60)), th.dim())]);
                w.blank();
            }
            Event::TaskListMarker(done) => w.text(if done { "[x] " } else { "[ ] " }, th.dim()),
            Event::Html(s) | Event::InlineHtml(s) => w.text(&s, th.dim()),
            Event::FootnoteReference(s) => w.text(&format!("[{s}]"), th.dim()),
            _ => {}
        }
    }
    if let Some((lang, body)) = code.take() {
        // (a code block still being written)
        w.raw(vec![Span::styled(if lang.is_empty() { "╭─".to_string() } else { format!("╭─ {lang} ") }, th.dim())]);
        for line in code_lines(&body, &lang, th) {
            w.raw([vec![Span::styled("│ ", th.dim())], line].concat());
        }
    }
    if let Some(t) = table.take() {
        for row in t.lines(width, th) {
            w.raw(row);
        }
    }
    w.end();
    while w.lines.last().is_some_and(|l| l.spans.is_empty()) {
        w.lines.pop();
    }
    w.lines
}

#[derive(Default)]
struct Table {
    rows: Vec<Vec<String>>,
    head: bool,
}

impl Table {
    /// The table in box lines; columns narrowed (their cells cut, marked …) when it's wider than the screen
    fn lines(&self, width: usize, th: &Theme) -> Vec<Vec<Span<'static>>> {
        let n = self.rows.iter().map(Vec::len).max().unwrap_or(0);
        if n == 0 {
            return vec![];
        }
        let mut cols = vec![1usize; n];
        for r in &self.rows {
            for (i, c) in r.iter().enumerate() {
                cols[i] = cols[i].max(c.trim().width());
            }
        }
        let room = width.saturating_sub(3 * n + 1).max(n * 3);
        while cols.iter().sum::<usize>() > room {
            let (i, _) = cols.iter().enumerate().max_by_key(|(_, w)| **w).unwrap();
            if cols[i] <= 3 {
                break;
            }
            cols[i] -= 1;
        }
        let edge = |l: &str, m: &str, r: &str| -> Vec<Span<'static>> {
            vec![Span::styled(format!("{l}{}{r}", cols.iter().map(|w| "─".repeat(w + 2)).collect::<Vec<_>>().join(m)), th.dim())]
        };
        let mut out = vec![edge("┌", "┬", "┐")];
        for (ri, r) in self.rows.iter().enumerate() {
            let mut line = vec![Span::styled("│", th.dim())];
            for (i, w) in cols.iter().enumerate() {
                let cut = cut_to(r.get(i).map(|c| c.trim()).unwrap_or(""), *w);
                let pad = w.saturating_sub(cut.width());
                let st = if ri == 0 && self.head { Style::default().add_modifier(Modifier::BOLD) } else { Style::default() };
                line.push(Span::styled(format!(" {cut}{} ", " ".repeat(pad)), st));
                line.push(Span::styled("│", th.dim()));
            }
            out.push(line);
            if ri == 0 && self.head && self.rows.len() > 1 {
                out.push(edge("├", "┼", "┤"));
            }
        }
        out.push(edge("└", "┴", "┘"));
        out
    }
}

/// A text cut to `w` columns, … at its end when it's cut
pub fn cut_to(s: &str, w: usize) -> String {
    if s.width() <= w {
        return s.to_string();
    }
    let mut out = String::new();
    let mut n = 0;
    for ch in s.chars() {
        let cw = ch.width().unwrap_or(0);
        if n + cw + 1 > w {
            break;
        }
        out.push(ch);
        n += cw;
    }
    out.push('…');
    out
}

/// Plain words wrapped at `width`, each line beginning with `first` (the first) or `rest`
pub fn plain(text: &str, width: usize, st: Style, first: Vec<Span<'static>>, rest: Vec<Span<'static>>) -> Vec<Line<'static>> {
    let mut w = Wrap::new(width);
    w.prefix(first, rest);
    w.text(text, st);
    w.end();
    w.lines
}

#[cfg(test)]
mod tests {
    use super::*;
    pub fn text(lines: &[Line]) -> Vec<String> {
        lines.iter().map(|l| l.spans.iter().map(|s| s.content.as_ref()).collect::<String>()).collect()
    }
    const TH: Theme = Theme { colour: true };
    #[test]
    fn wraps_words_and_wide_letters() {
        let l = plain("the cat sat on the mat today", 12, Style::default(), vec![], vec![]);
        assert_eq!(text(&l), ["the cat sat", "on the mat", "today"]);
        let k = plain("고양이가 잔다", 8, Style::default(), vec![], vec![]);
        assert!(text(&k).iter().all(|x| x.width() <= 8), "{:?}", text(&k));
        let long = plain(&"x".repeat(25), 10, Style::default(), vec![Span::raw("> ")], vec![Span::raw("  ")]);
        assert_eq!(text(&long), ["> xxxxxxxx", "  xxxxxxxx", "  xxxxxxxx", "  x"]);
        assert_eq!(text(&plain("a\nb", 10, Style::default(), vec![], vec![])), ["a", "b"]);
    }
    #[test]
    fn markdown_blocks() {
        let md = "# Title\n\nSome **bold** and `code`, a [link](https://a.example).\n\n- one\n- two\n  1. inner\n\n> quoted\n\n```rust\nfn main() {}\n```\n\n| a | b |\n|---|---|\n| 1 | 22 |\n";
        let l = render(md, 40, &TH);
        let t = text(&l);
        assert_eq!(t[0], "Title");
        assert!(t.iter().any(|x| x == "Some bold and code, a link"), "{t:?}");
        assert!(t.iter().any(|x| x == "(https://a.example)."), "{t:?}");
        assert!(t.iter().any(|x| x == "  • one") && t.iter().any(|x| x == "  • two"), "{t:?}");
        assert!(t.iter().any(|x| x == "      1. inner"), "{t:?}");
        assert!(t.iter().any(|x| x == "│ quoted"), "{t:?}");
        assert!(t.iter().any(|x| x == "╭─ rust ") && t.iter().any(|x| x == "│ fn main() {}"), "{t:?}");
        assert!(t.iter().any(|x| x == "│ a │ b  │") && t.iter().any(|x| x == "│ 1 │ 22 │"), "{t:?}");
        // (the code coloured with the terminal's own colours, by number)
        let code = l.iter().find(|x| text(std::slice::from_ref(*x))[0] == "│ fn main() {}").unwrap();
        assert!(code.spans.iter().any(|s| matches!(s.style.fg, Some(Color::Indexed(_)))), "{code:?}");
        assert!(l.iter().flat_map(|x| &x.spans).all(|s| s.style.bg.is_none()), "never a background");
    }
    #[test]
    fn no_colour_means_none() {
        let l = render("```python\nprint('x')\n```\n# h\n", 30, &Theme { colour: false });
        assert!(l.iter().flat_map(|x| &x.spans).all(|s| s.style.fg.is_none()));
    }
    #[test]
    fn wide_tables_are_narrowed() {
        let md = "| name | what |\n|---|---|\n| a | a very long cell that goes on and on and on |\n";
        let t = text(&render(md, 30, &TH));
        assert!(t.iter().all(|x| x.width() <= 30), "{t:?}");
        assert!(t.iter().any(|x| x.contains('…')));
    }
    #[test]
    fn a_code_block_being_written_shows() {
        let t = text(&render("Here:\n\n```sh\nls -la\n", 30, &TH));
        assert!(t.iter().any(|x| x == "│ ls -la"), "{t:?}");
    }
}
