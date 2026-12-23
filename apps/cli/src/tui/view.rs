//! The screen drawn: the chat (scrolled), a permission card, the message box with its completions, the status line, and the pickers

use super::app::{App, Item, Pick};
use super::md::{self, cut_to, Theme};
use ratatui::layout::{Constraint, Layout, Rect};
use ratatui::style::{Modifier, Style};
use ratatui::text::{Line, Span};
use ratatui::widgets::{Block, BorderType, Borders, Clear, Paragraph};
use ratatui::Frame;
use unicode_width::{UnicodeWidthChar, UnicodeWidthStr};

const SPIN: [&str; 4] = ["◐", "◓", "◑", "◒"];
const MOST_INPUT_ROWS: usize = 8;

fn spin() -> &'static str {
    let ms = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_millis()).unwrap_or(0);
    SPIN[(ms / 150) as usize % SPIN.len()]
}

/// One item of the chat in lines, `width` wide
pub fn item_lines(it: &Item, width: usize, details: bool, th: &Theme) -> Vec<Line<'static>> {
    let w = width.max(10);
    let mut out: Vec<Line<'static>> = vec![];
    match it {
        Item::User { text, files } => {
            out.extend(md::plain(text, w, Style::default().add_modifier(Modifier::BOLD), vec![Span::styled("› ", th.accent().add_modifier(Modifier::BOLD))], vec![Span::raw("  ")]));
            for f in files {
                out.push(Line::from(vec![Span::raw("  "), Span::styled(format!("+ {f}"), th.dim())]));
            }
        }
        Item::Note { text, bad } => {
            let st = if *bad { th.bad() } else { th.dim() };
            for l in text.split('\n') {
                out.extend(md::plain(l, w, st, vec![Span::raw("  ")], vec![Span::raw("  ")]));
            }
        }
        Item::Answer(a) => {
            out.push(Line::from(vec![Span::styled("● ", th.good()), Span::styled(if a.model.is_empty() { "askcat".to_string() } else { a.model.clone() }, th.dim())]));
            let pad = || vec![Span::raw("  ")];
            if !a.thought.trim().is_empty() {
                if details {
                    out.push(Line::from(vec![Span::raw("  "), Span::styled("▾ thinking", th.dim())]));
                    let bar = vec![Span::styled("  ┊ ", th.dim())];
                    for l in a.thought.trim().split('\n') {
                        out.extend(md::plain(l, w, th.dim().add_modifier(Modifier::ITALIC), bar.clone(), bar.clone()));
                    }
                } else {
                    let words = a.thought.split_whitespace().count();
                    out.push(Line::from(vec![Span::raw("  "), Span::styled(format!("▸ thought ({words} words) · Ctrl+O opens"), th.dim())]));
                }
            }
            for s in &a.steps {
                let (mark, st) = match s.state.as_str() {
                    "on" => (spin(), th.warn()),
                    "done" | "source" | "allowed once" | "allowed for this chat" => ("✓", th.good()),
                    "failed" | "error" | "not allowed" | "not answered in time" | "beyond the token" | "kept from you by the admin" | "turned off" => ("✗", th.bad()),
                    _ => ("·", th.dim()),
                };
                let tail = if matches!(s.state.as_str(), "done" | "on" | "source") { String::new() } else { format!(" ({})", s.state) };
                let head = format!("{} {}{}", s.kind, s.what, tail);
                out.push(Line::from(vec![Span::raw("  "), Span::styled(format!("{mark} "), st), Span::styled(cut_to(&head, w.saturating_sub(4)), th.dim())]));
                if details && !s.out.trim().is_empty() {
                    let lines: Vec<&str> = s.out.trim_end().split('\n').collect();
                    for l in lines.iter().take(20) {
                        out.push(Line::from(vec![Span::styled("    │ ", th.dim()), Span::styled(cut_to(l, w.saturating_sub(6)), th.dim())]));
                    }
                    if lines.len() > 20 {
                        out.push(Line::from(vec![Span::styled(format!("    │ … {} more lines", lines.len() - 20), th.dim())]));
                    }
                }
            }
            if !a.text.trim().is_empty() {
                for l in md::render(&a.text, w.saturating_sub(2), th) {
                    let mut spans = pad();
                    spans.extend(l.spans);
                    out.push(Line::from(spans));
                }
            }
            if a.live {
                let what = if let Some(f) = &a.sending {
                    format!("sending {f}…")
                } else if a.summarising {
                    "summarising the chat's older part first…".into()
                } else if a.waiting {
                    "waiting its turn on the server…".into()
                } else if a.text.is_empty() {
                    if a.thought.is_empty() { "thinking…".into() } else { "thinking… (Ctrl+O shows it)".into() }
                } else {
                    String::new()
                };
                out.push(Line::from(vec![Span::raw("  "), Span::styled(format!("{} {what}", spin()), th.warn())]));
            }
            if let Some(e) = &a.error {
                out.extend(md::plain(&format!("✗ {e}"), w, th.bad(), pad(), pad()));
            } else if a.stopped {
                out.push(Line::from(vec![Span::raw("  "), Span::styled("(stopped)", th.dim())]));
            }
        }
    }
    out
}

/// The chat's lines at a width: each item's (kept while it's unchanged), a blank line between them
pub fn transcript(app: &App, width: u16, th: &Theme) -> Vec<Line<'static>> {
    let mut out = vec![];
    let mut cache = app.cache.borrow_mut();
    for (i, it) in app.items.iter().enumerate() {
        let ver = app.vers.get(i).copied().unwrap_or(0);
        let live = matches!(it, Item::Answer(a) if a.live || a.steps.iter().any(|s| s.state == "on"));
        let lines = match cache.get(&i) {
            Some((v, w, d, l)) if *v == ver && *w == width && *d == app.details && !live => l.clone(),
            _ => {
                let l = item_lines(it, width as usize - 1, app.details, th);
                if !live {
                    cache.insert(i, (ver, width, app.details, l.clone()));
                }
                l
            }
        };
        if i > 0 {
            out.push(Line::default());
        }
        out.extend(lines.into_iter().map(|l| {
            let mut s = vec![Span::raw(" ")];
            s.extend(l.spans);
            Line::from(s)
        }));
    }
    out
}

/// The message box's lines, wrapped at `width`, and where its cursor is in them (row, column)
pub fn input_rows(lines: &[String], row: usize, col: usize, width: usize) -> (Vec<String>, (usize, usize)) {
    let width = width.max(4);
    let mut out = vec![];
    let mut cur = (0, 0);
    for (r, l) in lines.iter().enumerate() {
        let mut s = String::new();
        let mut w = 0;
        let mut n = 0;
        for ch in l.chars() {
            let cw = ch.width().unwrap_or(0);
            if w + cw > width {
                out.push(std::mem::take(&mut s));
                w = 0;
            }
            if r == row && n == col {
                cur = (out.len(), w);
            }
            s.push(ch);
            w += cw;
            n += 1;
        }
        if r == row && n <= col {
            if w >= width {
                out.push(std::mem::take(&mut s));
                w = 0;
            }
            cur = (out.len(), w);
        }
        out.push(s);
    }
    (out, cur)
}

/// The status line: the server, the account, the model, the mode, the apps on, how much of the context the last question took
pub fn status(app: &App, width: usize) -> String {
    let host = app.server.split("://").nth(1).unwrap_or(&app.server).trim_end_matches('/').to_string();
    let mut left: Vec<String> = vec![];
    if !host.is_empty() {
        left.push(host);
    }
    if !app.user.is_empty() {
        left.push(app.user.clone());
    }
    left.push(if app.chat.model.is_empty() { "no model".into() } else { app.chat.model.clone() });
    left.push(format!("mode: {}", app.mode()));
    let mut right: Vec<String> = vec![];
    let on = app.apps_on();
    if !on.is_empty() {
        right.push(format!("apps: {}", on.join(", ")));
    }
    if !app.chat.skills.is_empty() {
        right.push(if app.chat.skills == ["*"] { "skills: all".into() } else { format!("skills: {}", app.chat.skills.len()) });
    }
    if let Some(u) = app.usage {
        let k = |n: u64| if n >= 10_000 { format!("{}k", n / 1000) } else if n >= 1000 { format!("{:.1}k", n as f64 / 1000.0) } else { n.to_string() };
        right.push(match app.window() {
            Some(w) => format!("context {}/{} ({}%)", k(u), k(w), (u * 100 / w.max(1)).min(999)),
            None => format!("context {}", k(u)),
        });
    }
    if app.summed > 0 {
        right.push(format!("summary of the first {} exchanges", app.summed));
    }
    // (narrow: the least needed go first: the summary, skills, apps' names, the account, the server)
    loop {
        let l = left.join(" · ");
        let r = right.join(" · ");
        if l.width() + r.width() + 3 <= width || (left.len() <= 2 && right.is_empty()) {
            let gap = width.saturating_sub(l.width() + r.width() + 1).max(1);
            return cut_to(&format!(" {l}{}{r}", " ".repeat(gap)), width);
        }
        if right.len() > 1 {
            right.remove(0);
        } else if !right.is_empty() && right[0].starts_with("apps") {
            right[0] = format!("apps: {}", on.len());
            if l.width() + right[0].width() + 3 > width {
                right.clear();
            }
        } else if !right.is_empty() {
            right.clear();
        } else {
            left.remove(0);
        }
    }
}

pub fn draw(f: &mut Frame, app: &App, th: &Theme) {
    let area = f.area();
    let (rows, cur) = input_rows(&app.input.lines, app.input.row, app.input.col, area.width.saturating_sub(4) as usize);
    let input_h = rows.len().clamp(1, MOST_INPUT_ROWS) as u16 + 2;
    let card_lines = app.card.as_ref().map(|c| card_lines(c, area.width.saturating_sub(4) as usize, th));
    let card_h = card_lines.as_ref().map(|l| (l.len() as u16 + 2).min(area.height / 2)).unwrap_or(0);
    let [chat, card, input, line] = Layout::vertical([Constraint::Min(1), Constraint::Length(card_h), Constraint::Length(input_h), Constraint::Length(1)]).areas(area);

    // the chat
    let all = transcript(app, chat.width, th);
    let room = chat.height as usize;
    app.total.set(all.len());
    app.room.set(room);
    let most = all.len().saturating_sub(room);
    let top = app.top.map(|t| t.min(most)).unwrap_or(most);
    // (for the mouse: where it is, and each line's text, to select from: select.rs)
    app.chat_area.set((chat.x, chat.y, chat.width, chat.height));
    app.shown_top.set(top);
    *app.lines.borrow_mut() = all.iter().map(|l| l.spans.iter().map(|s| s.content.as_ref()).collect::<String>()).collect();
    let shown: Vec<Line> = all.into_iter().skip(top).take(room).collect();
    f.render_widget(Paragraph::new(shown), chat);
    if let Some(sel) = &app.sel {
        let buf = f.buffer_mut();
        for row in 0..chat.height {
            if let Some((a, b)) = sel.cols(top + row as usize, chat.width as usize) {
                for x in a.min(chat.width as usize)..b.min(chat.width as usize) {
                    let c = &mut buf[(chat.x + x as u16, chat.y + row)];
                    c.set_style(c.style().add_modifier(Modifier::REVERSED));
                }
            }
        }
    }
    if top < most {
        let more = format!(" ↓ {} more lines (PgDn) ", most - top);
        let r = Rect { x: chat.x + chat.width.saturating_sub(more.width() as u16 + 1), y: chat.y + chat.height.saturating_sub(1), width: (more.width() as u16).min(chat.width), height: 1 };
        f.render_widget(Paragraph::new(Span::styled(more, th.dim().add_modifier(Modifier::REVERSED))), r);
    }

    // the card
    if let (Some(c), Some(lines)) = (&app.card, card_lines) {
        let tool = c.card["tool"].as_str().unwrap_or("act");
        let b = Block::default().borders(Borders::ALL).border_type(BorderType::Rounded).border_style(th.warn()).title(Span::styled(format!(" askcat would use {tool} "), th.warn().add_modifier(Modifier::BOLD)));
        f.render_widget(Paragraph::new(lines).block(b), card);
        if let Some(w) = &c.why {
            let x = card.x + 1 + "Why not? ".width() as u16 + w.lines[0].chars().take(w.col).map(|ch| ch.width().unwrap_or(0) as u16).sum::<u16>();
            f.set_cursor_position((x.min(card.x + card.width.saturating_sub(2)), card.y + card.height.saturating_sub(2)));
        }
    }

    // the message box
    let title = if app.busy { " Esc stops the answer ".to_string() } else if app.files.is_empty() { String::new() } else { format!(" {} file{} attached ", app.files.len(), if app.files.len() == 1 { "" } else { "s" }) };
    let b = Block::default().borders(Borders::ALL).border_type(BorderType::Rounded).border_style(if app.card.is_some() || app.picker.is_some() { th.dim() } else { th.accent() }).title(Span::styled(title, th.dim()));
    let skip = (cur.0 + 1).saturating_sub(MOST_INPUT_ROWS);
    let body: Vec<Line> = if app.input.is_empty() && app.card.is_none() {
        vec![Line::from(Span::styled(if app.chat.id.is_none() { "Ask anything · / for commands · @ for a file" } else { "Go on with the chat · / for commands" }, th.dim()))]
    } else {
        rows.iter().skip(skip).take(MOST_INPUT_ROWS).map(|r| Line::raw(r.clone())).collect()
    };
    f.render_widget(Paragraph::new(body).block(b), input);
    if app.card.is_none() && app.picker.is_none() {
        f.set_cursor_position((input.x + 2 + cur.1 as u16, input.y + 1 + (cur.0 - skip) as u16));
    }
    let _ = input.inner(ratatui::layout::Margin { horizontal: 1, vertical: 1 });

    // the completions
    let done = app.completions();
    if !done.is_empty() {
        let h = (done.len().min(8) + 2) as u16;
        let w = done.iter().map(|(a, b)| a.width() + b.width() + 4).max().unwrap_or(20).min(area.width as usize - 2) as u16 + 2;
        let r = Rect { x: input.x + 1, y: input.y.saturating_sub(h), width: w.min(area.width.saturating_sub(2)), height: h.min(input.y) };
        let sel = app.pick_sel.min(done.len() - 1);
        let lines: Vec<Line> = done
            .iter()
            .enumerate()
            .skip(sel.saturating_sub(7))
            .take(8)
            .map(|(i, (a, b))| {
                let st = if i == sel { Style::default().add_modifier(Modifier::REVERSED) } else { Style::default() };
                Line::from(vec![Span::styled(format!(" {a} "), st.add_modifier(Modifier::BOLD)), Span::styled(format!(" {b}"), th.dim())])
            })
            .collect();
        f.render_widget(Clear, r);
        f.render_widget(Paragraph::new(lines).block(Block::default().borders(Borders::ALL).border_type(BorderType::Rounded).border_style(th.dim()).title(Span::styled(" Tab completes ", th.dim()))), r);
    }

    // the status line
    let s = match &app.hint {
        Some((h, _)) => cut_to(&format!(" {h}"), area.width as usize),
        None => status(app, area.width as usize),
    };
    f.render_widget(Paragraph::new(Span::styled(s, th.dim())), line);

    if let Some(p) = &app.picker {
        draw_picker(f, app, p, area, th);
    }
}

fn card_lines(c: &super::app::Card, width: usize, th: &Theme) -> Vec<Line<'static>> {
    let mut out = vec![];
    let what = c.card["what"].as_str().unwrap_or("");
    let lines: Vec<&str> = what.split('\n').collect();
    for l in lines.iter().take(10) {
        out.extend(md::plain(l, width, Style::default(), vec![], vec![]));
    }
    if lines.len() > 10 {
        out.push(Line::from(Span::styled(format!("… {} more lines", lines.len() - 10), th.dim())));
    }
    if let Some(also) = c.card.get("also").filter(|a| !a.is_null()) {
        let s = also.as_str().map(String::from).unwrap_or_else(|| also.to_string());
        out.extend(md::plain(&s, width, th.dim(), vec![], vec![]));
    }
    if let Some(w) = &c.why {
        out.push(Line::from(vec![Span::styled("Why not? ", th.warn()), Span::raw(w.text())]));
        out.push(Line::from(Span::styled("Enter sends your no with this · Esc goes back", th.dim())));
    } else {
        let mut keys = vec![Span::styled("[y]", th.good().add_modifier(Modifier::BOLD)), Span::raw(" once  ")];
        if crate::chat::sayable(&c.card).contains(&"chat") {
            keys.extend([Span::styled("[a]", th.good().add_modifier(Modifier::BOLD)), Span::raw(" for this chat  ")]);
        }
        keys.extend([Span::styled("[n]", th.bad().add_modifier(Modifier::BOLD)), Span::raw(" no  "), Span::styled("[e]", th.bad().add_modifier(Modifier::BOLD)), Span::raw(" no, and say why")]);
        out.push(Line::from(keys));
    }
    out
}

fn draw_picker(f: &mut Frame, _app: &App, p: &super::app::Picker, area: Rect, th: &Theme) {
    let w = area.width.saturating_sub(4).clamp(20, 110);
    let h = (area.height.saturating_sub(2)).min(area.height * 4 / 5).max(6);
    let r = Rect { x: area.x + (area.width - w) / 2, y: area.y + (area.height.saturating_sub(h)) / 2, width: w, height: h };
    f.render_widget(Clear, r);
    let b = Block::default().borders(Borders::ALL).border_type(BorderType::Rounded).border_style(th.accent()).title(Span::styled(format!(" {} ", p.title), Style::default().add_modifier(Modifier::BOLD)));
    let inner = b.inner(r);
    f.render_widget(b, r);
    let iw = inner.width as usize;
    let mut lines: Vec<Line> = vec![];
    let label = if p.kind == Pick::Chats { "Search: " } else { "Filter: " };
    lines.push(Line::from(vec![Span::styled(label, th.dim()), Span::raw(p.query.clone()), Span::styled("▏", th.accent())]));
    lines.push(Line::default());
    let shown = p.shown();
    let two = p.kind == Pick::Chats;
    let per = if two { 2 } else { 1 };
    let room = (inner.height as usize).saturating_sub(4) / per;
    let first = p.sel.saturating_sub(room.saturating_sub(1));
    if p.loading && shown.is_empty() {
        lines.push(Line::from(Span::styled(format!("{} …", spin()), th.dim())));
    } else if shown.is_empty() {
        lines.push(Line::from(Span::styled(if p.kind == Pick::Chats && !p.query.is_empty() { "No chat has those words." } else if p.kind == Pick::Chats { "No chats yet." } else { "Nothing here." }, th.dim())));
    }
    for (i, row) in shown.iter().enumerate().skip(first).take(room) {
        let sel = i == p.sel;
        let mark = if sel { "› " } else { "  " };
        let st = if row.disabled { th.dim() } else if sel { th.accent().add_modifier(Modifier::BOLD) } else { Style::default() };
        let state = if row.state.is_empty() { String::new() } else { format!("[{}] ", row.state) };
        let head = format!("{mark}{state}{}", row.label);
        let room_detail = iw.saturating_sub(head.width() + 2);
        let mut spans = vec![Span::styled(cut_to(&head, iw), st)];
        if room_detail > 4 && !row.detail.is_empty() {
            spans.push(Span::styled(format!("  {}", cut_to(&row.detail, room_detail)), th.dim()));
        }
        lines.push(Line::from(spans));
        if two {
            lines.push(Line::from(Span::styled(format!("    {}", cut_to(&row.sub, iw.saturating_sub(4))), th.dim())));
        }
    }
    let foot = match p.kind {
        Pick::Chats => format!("↑/↓ choose · Enter opens · type to search titles and words · Esc closes{}", if p.more { " · more: narrow it with words" } else { "" }),
        Pick::Apps => "↑/↓ choose · Space or ←/→: off, read only, all · Enter keeps · Esc keeps".into(),
        Pick::Skills => "↑/↓ choose · Space turns on or off · Enter keeps · Esc keeps".into(),
        _ => "↑/↓ choose · Enter picks · Esc closes".into(),
    };
    let body_h = inner.height.saturating_sub(1);
    f.render_widget(Paragraph::new(lines), Rect { height: body_h, ..inner });
    f.render_widget(Paragraph::new(Span::styled(cut_to(&foot, iw), th.dim())), Rect { y: inner.y + body_h, height: 1, ..inner });
}
