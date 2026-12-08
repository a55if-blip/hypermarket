"""SQLite inventory store. All values are bound parameters; stored rows stay untrusted."""
import json
import sqlite3
from datetime import date
from pathlib import Path


def connect(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    return con


def setup(path):
    con = connect(path)
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS sellers (
          source TEXT NOT NULL, seller_id TEXT NOT NULL, name TEXT,
          profile_url TEXT, first_seen TEXT, last_seen TEXT,
          PRIMARY KEY (source, seller_id)
        );
        CREATE TABLE IF NOT EXISTS products (
          id TEXT PRIMARY KEY, url TEXT UNIQUE NOT NULL, title TEXT,
          price_mvr REAL, condition TEXT, location TEXT, description TEXT,
          seller_id TEXT, seller_name TEXT, image_url TEXT, source TEXT,
          first_seen TEXT, last_seen TEXT, raw_json TEXT
        );
        CREATE INDEX IF NOT EXISTS products_seller ON products(seller_id);
        CREATE INDEX IF NOT EXISTS products_price ON products(price_mvr);
        CREATE TABLE IF NOT EXISTS runs (
          run_id INTEGER PRIMARY KEY AUTOINCREMENT, started TEXT, finished TEXT,
          fetched INTEGER, new INTEGER, updated INTEGER
        );
        """
    )
    con.commit()
    return con


def sync(con, items):
    today = date.today().isoformat()
    new = updated = 0
    cur = con.cursor()
    cur.execute("INSERT INTO runs(started) VALUES(?)", (today,))
    run_id = cur.lastrowid
    for item in items:
        seller_id = item.get("seller_id") or "unknown"
        cur.execute(
            "INSERT INTO sellers(source,seller_id,name,profile_url,first_seen,last_seen) "
            "VALUES(?,?,?,?,?,?) ON CONFLICT(source,seller_id) DO UPDATE SET "
            "name=excluded.name,last_seen=excluded.last_seen",
            (item.get("source", "ibay.com.mv"), seller_id, item.get("seller_name"),
             f"https://ibay.com.mv/index.php?page=profile&id={seller_id}" if seller_id != "unknown" else None,
             today, today),
        )
        exists = cur.execute("SELECT 1 FROM products WHERE id=?", (item["id"],)).fetchone()
        cur.execute(
            "INSERT INTO products(id,url,title,price_mvr,condition,location,description,"
            "seller_id,seller_name,image_url,source,first_seen,last_seen,raw_json) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
            "title=excluded.title,price_mvr=excluded.price_mvr,condition=excluded.condition,"
            "location=excluded.location,description=excluded.description,"
            "seller_id=excluded.seller_id,seller_name=excluded.seller_name,"
            "image_url=excluded.image_url,last_seen=excluded.last_seen,raw_json=excluded.raw_json",
            (item["id"], item["url"], item.get("title"), item.get("price_mvr"),
             item.get("condition"), item.get("location"), item.get("description"),
             seller_id, item.get("seller_name"), item.get("image_url"),
             item.get("source", "ibay.com.mv"), today, today,
             json.dumps(item, ensure_ascii=False)),
        )
        if exists:
            updated += 1
        else:
            new += 1
    cur.execute("UPDATE runs SET finished=?,fetched=?,new=?,updated=? WHERE run_id=?",
                (today, len(items), new, updated, run_id))
    con.commit()
    return new, updated


def search(con, query="", seller=None, limit=50, min_price=None, max_price=None):
    sql = "SELECT * FROM products WHERE 1=1"
    args = []
    if query:
        sql += " AND (title LIKE ? OR description LIKE ? OR location LIKE ?)"
        args += [f"%{query}%"] * 3
    if seller:
        sql += " AND seller_name LIKE ?"
        args.append(f"%{seller}%")
    if min_price is not None:
        sql += " AND price_mvr >= ?"
        args.append(min_price)
    if max_price is not None:
        sql += " AND price_mvr <= ?"
        args.append(max_price)
    sql += " ORDER BY last_seen DESC, title LIMIT ?"
    args.append(limit)
    return [dict(r) for r in con.execute(sql, args).fetchall()]
