"""What askcat keeps of an account goes with the account, at once.

corecat gives an account's number again: `users.id` is the highest there is and one more, so the number of the latest one, deleted, is the next one's. What was left under it would be the new person's: their words
for the model (askcat_profile), their providers, what they used. corecat's own tables hang on `users` by a foreign key; askcat's older ones don't, and SQLite can't give one to a table that's there. So triggers on
`users` do it (`ensure`): as an account is deleted, and once more as one is made, as something late may have been written meanwhile.

A new table says `user_id integer not null references users(id) on delete cascade`, and needs nothing here. tests/test_accounts.py looks at every table there is and fails for one that's left out.

NEVER DROP OR RENAME A TABLE NAMED HERE without dropping its triggers first (<table>_gone, <table>_new), in the same step: a trigger that names a table that isn't there fails, and with it the deletion of any account.

What the server has in memory under an account's number is told apart by when the account was made (`same`)."""

TABLES = ('askcat_files', 'askcat_held', 'askcat_modes', 'askcat_providers', 'askcat_access', 'askcat_profile', 'askcat_usage', 'askcat_suits')  # (from before: no foreign key. No new one here)
THROUGH = {'askcat_keys': ('provider_id', 'askcat_providers', 'id')}  # (an account's by way of another table)
NOBODYS = ('askcat_sources',)  # (the server's own)
# (where a row says when it's from: one from before its account was made is somebody else's. askcat_modes, askcat_access and askcat_suits don't say)
OLDER = {'askcat_files': 'made < u.created_at', 'askcat_held': 'seen < u.created_at', 'askcat_providers': 'created_at < u.created_at', 'askcat_profile': 'changed_at < u.created_at',
         'askcat_usage': "day < strftime('%Y-%m-%d', u.created_at, 'unixepoch', 'localtime')"}


def _there(conn) -> set:
    return {r[0] for r in conn.execute("select name from sqlite_master where type = 'table'")}


def ensure(conn) -> bool:
    """The triggers, where they aren't (a corecat that made `users` anew would lose them, as SQLite does); and none left of a table that's gone. Whether any was missing. Inside a transaction. (Each by `execute`: the
    text of a step is cut at its semicolons, and a trigger has some)"""
    have, want = _there(conn), {}
    for t in TABLES:
        if t in have:
            want[f'{t}_gone'] = f'CREATE TRIGGER {t}_gone AFTER DELETE ON users BEGIN DELETE FROM {t} WHERE user_id = old.id; END'
            want[f'{t}_new'] = f'CREATE TRIGGER {t}_new AFTER INSERT ON users BEGIN DELETE FROM {t} WHERE user_id = new.id; END'
    for t, (by, of, key) in THROUGH.items():
        if {t, of} <= have:
            want[f'{t}_gone'] = f'CREATE TRIGGER {t}_gone AFTER DELETE ON {of} BEGIN DELETE FROM {t} WHERE {by} = old.{key}; END'
    now = {r[0]: r[1] for r in conn.execute("select name, sql from sqlite_master where type = 'trigger'")}
    for n in {f'{t}_{when}' for t in (*TABLES, *THROUGH) for when in ('gone', 'new')} & set(now) - set(want):
        conn.execute(f'drop trigger {n}')
    missing = {n: sql for n, sql in want.items() if now.get(n) != sql}
    for n, sql in missing.items():
        conn.execute(f'drop trigger if exists {n}')
        conn.execute(sql)
    return bool(missing)


def clean(conn) -> dict:
    """What's there of accounts that aren't any more, and what had passed from one to the next, as far as its time tells. How many rows of each table went. A note of a file going leaves the file: without one askcat
    never deletes it (made.py)"""
    have, went = _there(conn), {}
    for t in TABLES:
        if t in have:
            went[t] = conn.execute(f'delete from {t} where user_id not in (select id from users)').rowcount
            if t in OLDER:
                went[t] += conn.execute(f'delete from {t} where exists (select 1 from users u where u.id = {t}.user_id and {t}.{OLDER[t]})').rowcount
    for t, (by, of, key) in THROUGH.items():
        if {t, of} <= have:
            went[t] = conn.execute(f'delete from {t} where {by} not in (select {key} from {of})').rowcount
    return {t: n for t, n in went.items() if n}


def step(conn):
    """A schema step: once, all of it or none, the database copied first"""
    ensure(conn)
    clean(conn)


def at_start(db):
    """Each time the server starts: nothing, as a rule"""
    with db.all_or_nothing():
        if ensure(db.conn):
            clean(db.conn)


def same(db, user) -> bool:
    """This account is still there, and it's this one"""
    r = db.one('select created_at from users where id = ?', user['id'])
    return bool(r) and r['created_at'] == user['created_at']
