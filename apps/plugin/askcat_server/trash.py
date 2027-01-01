"""The chats' trash, emptied by the server itself of what's been there longer than it's kept (TRASH_DAYS, as askcat-web's), with no
browser needed: in the server's hourly tidy.

An account's chats are askcat-web's data in corecat's sync (/api/askcat/sync: a whole copy now and then, and the changes after it).
Read here as the page reads them (the copy, then each change in order: chats.ts's applyOne, as far as the trash needs it), what's been in
the trash too long is deleted as the page deletes it: a 'del' change for each, numbered after the rest, so every browser takes it as any
other (looked at and written as one, so it's written once, however often this runs). With them go the files askcat kept for them
(uploads, drawn pictures: `own` on the attachment), if they're its own beyond doubt and nothing else wants them (made.py's drop); files picked from My files are the person's and stay.
A browser that deletes one for good meanwhile ("Delete permanently") does the same: a chat or file gone already is simply skipped."""
import json
import time

TRASH_DAYS = 30
APP = 'askcat'


class Unreadable(Exception):
    """Something of an account's chats can't be read: what they have isn't known"""


def chats_of(db, uid: int, sure: bool = False) -> dict:
    """The account's chats as they are now: id -> record (only what the trash needs: parent, trashed, turns' files).
    What can't be read is passed over; `sure`: Unreadable instead (for what's deleted by it)"""
    snap = db.one('select seq, body from sync_snapshots where user_id = ? and app = ?', uid, APP)
    data: dict = {}
    after = 0
    if snap:
        try:
            body = json.loads(snap['body'])
            data = {k: v for k, v in body.items() if isinstance(v, dict)} if isinstance(body, dict) else {}
            if sure and (not isinstance(body, dict) or len(data) != len(body)):
                raise Unreadable
        except ValueError:
            if sure:
                raise Unreadable from None
            data = {}
        after = snap['seq']
    for row in db.q('select body, at from sync_ops where user_id = ? and app = ? and seq > ? order by seq', uid, APP, after):
        try:
            c = json.loads(row['body'])
        except ValueError:
            c = None
        if not isinstance(c, dict):
            if sure:
                raise Unreadable
            continue
        k, cid = c.get('k'), c.get('id')
        if k in ('chat', 'group') and isinstance(cid, str):
            rec = data.setdefault(cid, {'turns': []})
            rec.update({'id': cid, **({'kind': 'group'} if k == 'group' else {})})
            for f in ('title', 'model', 'at'):
                if f in c:
                    rec[f] = c[f]
            if k == 'chat' and isinstance(c.get('mode'), str):
                rec['mode'] = c['mode']
            for f in ('think', 'web', 'from', 'branchOf'):  # (what an export takes along: exporter.py)
                if c.get(f) is not None:
                    rec[f] = c[f]
            if c.get('named'):
                rec['named'] = True
            for f in ('mcp', 'skills', 'work'):  # (its menus and its workspace, as the web set them: the terminal app sends them with its questions, outside.py)
                if k == 'chat' and c.get(f) is not None:
                    rec[f] = c[f]
        elif k == 'autoname' and cid in data:
            data[cid]['auto'] = c.get('title')
        elif k == 'allow' and cid in data and isinstance(c.get('tool'), str):  # (a tool the person lets do as it will, in this chat: perm.py)
            data[cid]['allowed'] = [*(x for x in data[cid].get('allowed') or [] if x != c['tool']), *([c['tool']] if c.get('on') else [])]
        elif k == 'about' and cid in data:  # (a summary, a note: the model's own tools, workspace.py)
            if isinstance(c.get('summary'), str):
                data[cid]['summary'] = c['summary']
            if isinstance(c.get('note'), dict):
                data[cid]['notes'] = [*(data[cid].get('notes') or []), c['note']][-50:]
        elif k == 'undone' and c.get('chat') in data:  # (steps in the workspace the person took back)
            rec = data[c['chat']]
            rec['turns'] = [{**t, 'work': {**t['work'], 'steps': [{**s, 'undone': True} if i in (c.get('steps') or []) else s for i, s in enumerate(t['work'].get('steps') or [])]}}
                            if t.get('id') == c.get('turn') and isinstance(t.get('work'), dict) else t for t in rec.get('turns', [])]
        elif k == 'del':
            data.pop(cid, None)
        elif k == 'place' and cid in data:
            data[cid]['parent'] = c.get('parent')
            if isinstance(c.get('rank'), (int, float)):
                data[cid]['rank'] = c['rank']
        elif k == 'fav' and cid in data:
            data[cid]['fav'] = bool(c.get('fav'))
        elif k == 'followups' and c.get('chat') in data and c.get('turn') not in data[c['chat']].get('cut', []):
            data[c['chat']]['followups'] = {'turn': c.get('turn'), 'items': c.get('items')}
        elif k == 'trash' and cid in data:
            if c.get('at'):  # (since when: by the server's own time as the change came, never by what the change says of itself)
                data[cid]['trashed'] = row['at'] * 1000 if isinstance(row['at'], (int, float)) else c['at']
            else:
                data[cid].pop('trashed', None)
        elif k == 'cut' and c.get('chat') in data:  # (an edited prompt: it and what came after, gone)
            rec, gone = data[c['chat']], [x for x in c.get('ids') or [] if isinstance(x, str)]
            rec['loose'] = [*rec.get('loose', []), *(f['node'] for t in rec.get('turns', []) if t.get('id') in gone for f in own_files(t))]
            # (and those that aren't askcat's: not deleted with it, but still wanted, as Undo brings the turn back)
            rec['left'] = [*rec.get('left', []), *(f['node'] for t in rec.get('turns', []) if t.get('id') in gone for f in t.get('files') or [] if isinstance(f, dict) and not f.get('own') and isinstance(f.get('node'), str))]
            rec['turns'] = [t for t in rec.get('turns', []) if t.get('id') not in gone]
            rec['milestones'] = [m for m in rec.get('milestones') or [] if m.get('turn') not in gone]
            rec['cut'] = [*rec.get('cut', []), *gone][-400:]
        elif k == 'uncut' and c.get('chat') in data:  # (an edit undone, or done again: what it took out, back)
            rec, back = data[c['chat']], [t for t in c.get('turns') or [] if isinstance(t, dict)]
            ids, nodes = {t.get('id') for t in back}, {f['node'] for t in back for f in own_files(t)}
            picked = {f.get('node') for t in back for f in t.get('files') or [] if isinstance(f, dict) and not f.get('own')}
            rec['turns'] = [*(t for t in rec.get('turns', []) if t.get('id') not in ids), *back]
            rec['cut'] = [x for x in rec.get('cut', []) if x not in ids]
            rec['loose'] = [n for n in rec.get('loose', []) if n not in nodes]
            rec['left'] = [n for n in rec.get('left', []) if n not in picked]
            rec['milestones'] = [*(m for m in rec.get('milestones') or [] if m.get('turn') not in ids), *(m for m in c.get('milestones') or [] if isinstance(m, dict))]
        elif k in ('milestone', 'mark', 'markline', 'unmark') and c.get('chat') in data:  # (as chats.ts: one made by hand stays as it is, one removed isn't made again by itself)
            rec, turn = data[c['chat']], c.get('turn')
            marks, off = rec.get('milestones') or [], rec.get('unmarked') or []
            was = next((m for m in marks if m.get('turn') == turn), None)
            others = [m for m in marks if m is not was]
            if k == 'milestone' and turn not in off and not (was or {}).get('own') and turn not in rec.get('cut', []):
                rec['milestones'] = [*others, {f: c.get(f) for f in ('turn', 'at', 'line')}]
            elif k == 'mark':
                rec['milestones'] = [*others, {f: c[f] for f in ('turn', 'at', 'line', 'own') if f in c}]
                rec['unmarked'] = [x for x in off if x != turn]
            elif k == 'markline' and was:
                rec['milestones'] = [*others, {**was, 'line': c.get('line')}]
            elif k == 'unmark':
                rec['milestones'] = others
                rec['unmarked'] = [x for x in off if x != turn] + ([] if c.get('again') else [turn])
        elif k == 'turn' and c.get('chat') in data and isinstance(c.get('turn'), dict):
            if c['turn'].get('id') in data[c['chat']].get('cut', []):
                continue  # (an answer that ended after its question was edited: out with it)
            was = next((t for t in data[c['chat']].get('turns', []) if t.get('id') == c['turn'].get('id')), None)
            if was and was.get('seen') and c['turn'].get('stopped') and not c['turn'].get('seen'):
                continue  # (stopped: as the person saw it, not what the server had by then)
            turns = [t for t in data[c['chat']].get('turns', []) if t.get('id') != c['turn'].get('id')]
            data[c['chat']]['turns'] = turns + [c['turn']]
    return data


def own_files(turn: dict) -> list[dict]:
    """A turn's files that askcat keeps itself (uploaded in it, or drawn)"""
    return [f for f in turn.get('files') or [] if isinstance(f, dict) and f.get('own') and isinstance(f.get('node'), str)]


def files_of(data: dict, ids) -> set[str]:
    """askcat's own files of these chats, in their turns or left by an edit"""
    return {n for cid in ids for n in [*(f['node'] for t in data[cid].get('turns', []) for f in own_files(t)), *(data[cid].get('loose') or [])] if isinstance(n, str)}


def nodes_of(data: dict) -> set[str]:
    """Every file any of these chats names, askcat's own or not, in their turns or left by an edit"""
    return {n for c in data.values() for n in [*(f.get('node') for t in c.get('turns', []) for f in [*(t.get('files') or []), *((t.get('work') or {}).get('files') or [])] if isinstance(f, dict)), *(c.get('loose') or []), *(c.get('left') or [])] if isinstance(n, str)}


def overdue(data: dict, now_ms: float) -> list[str]:
    """Those in the trash longer than TRASH_DAYS (a group's: with all that's in it)"""
    gone = {cid for cid, c in data.items() if isinstance(c.get('trashed'), (int, float)) and now_ms - c['trashed'] > TRASH_DAYS * 864e5}
    more = True
    while more:  # (what's in a group that goes, goes with it)
        more = False
        for cid, c in data.items():
            if cid not in gone and c.get('parent') in gone:
                gone.add(cid)
                more = True
    return sorted(gone)


def empty(core, now: float | None = None) -> int:
    """Each account's chats past their time in the trash, deleted, with askcat's own files for them. How many went"""
    from . import made
    db = core.db
    now = time.time() if now is None else now
    n = 0
    for u in db.q('select distinct user_id from sync_ops where app = ? union select user_id from sync_snapshots where app = ?', APP, APP):
        uid = u['user_id']
        # (read and deleted as one: a chat taken out of the trash just before isn't deleted; and the files as they're deleted, each looked at again by `drop`: a chat that's there after all keeps its own)
        with db.all_or_nothing():
            if (data := made.chats(db, uid)) is None:
                continue
            ids = overdue(data, now * 1000)
            files = files_of(data, ids)
            for cid in ids:
                seq = core.sync_head(uid, APP) + 1
                db.run('insert into sync_ops (user_id, app, seq, op_id, device, at, body) values (?, ?, ?, ?, ?, ?, ?)',
                       uid, APP, seq, f'purge-{seq}-{cid}'[:64], 'askcat-server', now, json.dumps({'k': 'del', 'id': cid}, separators=(',', ':')))
                n += 1
        if not ids:
            continue
        core.notify([uid], 'head', {'app': APP, 'head': core.sync_head(uid, APP)})
        made.drop(core, uid, files)
    return n

