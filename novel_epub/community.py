"""Okuma sitesinin topluluk verisi: favoriler, puanlar, yorumlar (yanıt, beğeni, spoiler), okunan bölümler, profil.

Tek SQLite dosyası (site-veri/topluluk.db). Her çağrı kendi bağlantısını açar: site çok iş parçacıklı çalışır.
"""
from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

MAX_COMMENT = 2000
MAX_BIO = 300
RATE = (5, 60)  # dakikada en çok 5 yorum
DAILY = 150

SCHEMA = """
CREATE TABLE IF NOT EXISTS favorites (user TEXT, slug TEXT, t INTEGER, PRIMARY KEY (user, slug));
CREATE TABLE IF NOT EXISTS ratings (user TEXT, slug TEXT, score INTEGER, t INTEGER, PRIMARY KEY (user, slug));
CREATE TABLE IF NOT EXISTS comments (
  id INTEGER PRIMARY KEY AUTOINCREMENT, user TEXT NOT NULL, slug TEXT NOT NULL, chapter INTEGER NOT NULL DEFAULT 0,
  body TEXT NOT NULL, spoiler INTEGER NOT NULL DEFAULT 0, parent INTEGER, t INTEGER NOT NULL, deleted INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS comments_place ON comments (slug, chapter);
CREATE INDEX IF NOT EXISTS comments_user ON comments (user);
CREATE TABLE IF NOT EXISTS likes (comment INTEGER, user TEXT, PRIMARY KEY (comment, user));
CREATE TABLE IF NOT EXISTS reads (user TEXT, slug TEXT, chapter INTEGER, t INTEGER, PRIMARY KEY (user, slug, chapter));
CREATE TABLE IF NOT EXISTS profiles (user TEXT PRIMARY KEY, bio TEXT NOT NULL DEFAULT '', joined INTEGER);
CREATE TABLE IF NOT EXISTS admins (user TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS picks (slug TEXT PRIMARY KEY, note TEXT NOT NULL DEFAULT '', user TEXT, t INTEGER);
"""


class CommentError(ValueError):
    """Kullanıcıya gösterilecek yorum hatası."""


class Community:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        with self._db() as db:
            db.executescript(SCHEMA)

    def _db(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    def _write(self, sql: str, args: tuple = ()) -> sqlite3.Cursor:
        with self._lock, self._db() as db:
            return db.execute(sql, args)

    # --- profil -------------------------------------------------------------------------------------------
    def touch(self, user: str) -> None:
        """İlk girişte katılma zamanını yazar."""
        self._write("INSERT OR IGNORE INTO profiles (user, bio, joined) VALUES (?, '', ?)", (user, int(time.time())))

    def profile(self, user: str) -> dict:
        with self._db() as db:
            r = db.execute("SELECT bio, joined FROM profiles WHERE user = ?", (user,)).fetchone()
            stats = {
                "read": db.execute("SELECT COUNT(*) FROM reads WHERE user = ?", (user,)).fetchone()[0],
                "favorites": db.execute("SELECT COUNT(*) FROM favorites WHERE user = ?", (user,)).fetchone()[0],
                "comments": db.execute("SELECT COUNT(*) FROM comments WHERE user = ? AND deleted = 0",
                                       (user,)).fetchone()[0],
                "ratings": db.execute("SELECT COUNT(*) FROM ratings WHERE user = ?", (user,)).fetchone()[0],
            }
        return {"bio": r["bio"] if r else "", "joined": r["joined"] if r else None, **stats}

    def set_bio(self, user: str, bio: str) -> None:
        bio = " ".join((bio or "").split())[:MAX_BIO]
        self.touch(user)
        self._write("UPDATE profiles SET bio = ? WHERE user = ?", (bio, user))

    # --- okunan bölümler ------------------------------------------------------------------------------------
    def mark_read(self, user: str, slug: str, chapter: int) -> None:
        self._write("INSERT OR IGNORE INTO reads (user, slug, chapter, t) VALUES (?, ?, ?, ?)",
                    (user, slug, int(chapter), int(time.time())))

    def read_counts(self, user: str) -> dict[str, int]:
        with self._db() as db:
            return {r[0]: r[1] for r in db.execute(
                "SELECT slug, COUNT(*) FROM reads WHERE user = ? GROUP BY slug", (user,))}

    def reader_counts(self) -> dict[str, int]:
        """Kitap → en az bir bölümünü okuyan kişi sayısı."""
        with self._db() as db:
            return {r[0]: r[1] for r in db.execute("SELECT slug, COUNT(DISTINCT user) FROM reads GROUP BY slug")}

    def comment_counts(self) -> dict[str, int]:
        with self._db() as db:
            return {r[0]: r[1] for r in db.execute(
                "SELECT slug, COUNT(*) FROM comments WHERE deleted = 0 GROUP BY slug")}

    # --- favoriler ve puanlar -------------------------------------------------------------------------------
    def toggle_favorite(self, user: str, slug: str) -> bool:
        with self._lock, self._db() as db:
            if db.execute("DELETE FROM favorites WHERE user = ? AND slug = ?", (user, slug)).rowcount:
                return False
            db.execute("INSERT INTO favorites (user, slug, t) VALUES (?, ?, ?)", (user, slug, int(time.time())))
            return True

    def favorites(self, user: str) -> list[str]:
        with self._db() as db:
            return [r[0] for r in db.execute("SELECT slug FROM favorites WHERE user = ? ORDER BY t DESC", (user,))]

    def favorite_counts(self) -> dict[str, int]:
        with self._db() as db:
            return {r[0]: r[1] for r in db.execute("SELECT slug, COUNT(*) FROM favorites GROUP BY slug")}

    def rate(self, user: str, slug: str, score: int) -> None:
        if score == 0:
            self._write("DELETE FROM ratings WHERE user = ? AND slug = ?", (user, slug))
        elif 1 <= score <= 5:
            self._write("INSERT OR REPLACE INTO ratings (user, slug, score, t) VALUES (?, ?, ?, ?)",
                        (user, slug, score, int(time.time())))
        else:
            raise ValueError(score)

    def my_rating(self, user: str, slug: str) -> int:
        with self._db() as db:
            r = db.execute("SELECT score FROM ratings WHERE user = ? AND slug = ?", (user, slug)).fetchone()
        return r[0] if r else 0

    def ratings(self) -> dict[str, tuple[float, int]]:
        """Kitap → (ortalama, oy sayısı)."""
        with self._db() as db:
            return {r[0]: (round(r[1], 1), r[2]) for r in db.execute(
                "SELECT slug, AVG(score), COUNT(*) FROM ratings GROUP BY slug")}

    # --- yorumlar -------------------------------------------------------------------------------------------
    def add_comment(self, user: str, slug: str, chapter: int, body: str, spoiler: bool = False,
                    parent: int | None = None) -> int:
        body = "\n".join(line.rstrip() for line in (body or "").strip().splitlines())
        while "\n\n\n" in body:
            body = body.replace("\n\n\n", "\n\n")
        if not body:
            raise CommentError("Yorum boş olamaz.")
        if len(body) > MAX_COMMENT:
            raise CommentError(f"Yorum en çok {MAX_COMMENT} karakter olabilir.")
        now = int(time.time())
        with self._lock, self._db() as db:
            n, window = RATE
            if db.execute("SELECT COUNT(*) FROM comments WHERE user = ? AND t > ?", (user, now - window)).fetchone()[0] >= n:
                raise CommentError("Çok hızlı yorum yazıyorsun; bir dakika sonra yeniden dene.")
            if db.execute("SELECT COUNT(*) FROM comments WHERE user = ? AND t > ?", (user, now - 86400)).fetchone()[0] >= DAILY:
                raise CommentError("Bugünlük yorum sınırına ulaştın.")
            if parent is not None:
                p = db.execute("SELECT slug, chapter, parent FROM comments WHERE id = ? AND deleted = 0",
                               (parent,)).fetchone()
                if not p or p["slug"] != slug or p["chapter"] != chapter:
                    raise CommentError("Yanıtladığın yorum bulunamadı.")
                parent = p["parent"] or parent  # tek seviye: yanıta yanıt, ana yoruma bağlanır
            cur = db.execute("INSERT INTO comments (user, slug, chapter, body, spoiler, parent, t) "
                             "VALUES (?, ?, ?, ?, ?, ?, ?)", (user, slug, int(chapter), body, int(bool(spoiler)), parent, now))
            return int(cur.lastrowid)

    def delete_comment(self, cid: int, user: str) -> dict | None:
        """Yalnız sahibi siler; yanıtı olan yorum "silindi" diye kalır. Yorumun yeri döner (geri yönlendirme için)."""
        with self._lock, self._db() as db:
            r = db.execute("SELECT slug, chapter, user FROM comments WHERE id = ?", (cid,)).fetchone()
            if not r or r["user"] != user:
                return None
            has_replies = db.execute("SELECT 1 FROM comments WHERE parent = ? AND deleted = 0", (cid,)).fetchone()
            if has_replies:
                db.execute("UPDATE comments SET deleted = 1, body = '' WHERE id = ?", (cid,))
            else:
                db.execute("DELETE FROM comments WHERE id = ?", (cid,))
                db.execute("DELETE FROM likes WHERE comment = ?", (cid,))
            return {"slug": r["slug"], "chapter": r["chapter"]}

    def toggle_like(self, cid: int, user: str) -> tuple[bool, int] | None:
        with self._lock, self._db() as db:
            r = db.execute("SELECT user FROM comments WHERE id = ? AND deleted = 0", (cid,)).fetchone()
            if not r:
                return None
            if db.execute("DELETE FROM likes WHERE comment = ? AND user = ?", (cid, user)).rowcount:
                on = False
            else:
                db.execute("INSERT INTO likes (comment, user) VALUES (?, ?)", (cid, user))
                on = True
            count = db.execute("SELECT COUNT(*) FROM likes WHERE comment = ?", (cid,)).fetchone()[0]
            return on, count

    def comments(self, slug: str, chapter: int | None, viewer: str, order: str = "new") -> list[dict]:
        """Ana yorumlar (yanıtlarıyla). chapter None: kitabın bütün yorumları. order: new | top (çok beğenilen)."""
        sql = ("SELECT c.*, (SELECT COUNT(*) FROM likes l WHERE l.comment = c.id) AS likes, "
               "EXISTS (SELECT 1 FROM likes l WHERE l.comment = c.id AND l.user = ?) AS liked "
               "FROM comments c WHERE slug = ?")
        args: tuple = (viewer, slug)
        if chapter is not None:
            sql += " AND chapter = ?"
            args += (int(chapter),)
        with self._db() as db:
            rows = [dict(r) for r in db.execute(sql + " ORDER BY t", args)]
        top = [r for r in rows if not r["parent"]]
        by_id = {r["id"]: r for r in top}
        for r in top:
            r["replies"] = []
        for r in rows:
            if r["parent"] and r["parent"] in by_id:
                by_id[r["parent"]]["replies"].append(r)
        top = [r for r in top if not r["deleted"] or r["replies"]]
        if order == "top":
            top.sort(key=lambda r: (-r["likes"], -r["t"]))
        else:
            top.sort(key=lambda r: -r["t"])
        return top

    def comment_count(self, slug: str, chapter: int | None = None) -> int:
        with self._db() as db:
            if chapter is None:
                return db.execute("SELECT COUNT(*) FROM comments WHERE slug = ? AND deleted = 0", (slug,)).fetchone()[0]
            return db.execute("SELECT COUNT(*) FROM comments WHERE slug = ? AND chapter = ? AND deleted = 0",
                              (slug, int(chapter))).fetchone()[0]

    def chapter_comment_counts(self, slug: str) -> dict[int, int]:
        with self._db() as db:
            return {r[0]: r[1] for r in db.execute(
                "SELECT chapter, COUNT(*) FROM comments WHERE slug = ? AND chapter > 0 AND deleted = 0 GROUP BY chapter",
                (slug,))}

    def recent_comments(self, limit: int = 6, user: str | None = None) -> list[dict]:
        sql = "SELECT id, user, slug, chapter, body, spoiler, t FROM comments WHERE deleted = 0"
        args: tuple = ()
        if user:
            sql += " AND user = ?"
            args = (user,)
        with self._db() as db:
            return [dict(r) for r in db.execute(sql + " ORDER BY t DESC LIMIT ?", (*args, limit))]

    # --- yöneticiler ve çevirmenin seçimi --------------------------------------------------------------------
    def set_admin(self, user: str, on: bool = True) -> None:
        if on:
            self._write("INSERT OR IGNORE INTO admins (user) VALUES (?)", (user,))
        else:
            self._write("DELETE FROM admins WHERE user = ?", (user,))

    def is_admin(self, user: str | None) -> bool:
        if not user:
            return False
        with self._db() as db:
            return db.execute("SELECT 1 FROM admins WHERE user = ?", (user,)).fetchone() is not None

    def picks(self) -> list[dict]:
        with self._db() as db:
            return [dict(r) for r in db.execute("SELECT slug, note, user, t FROM picks ORDER BY t DESC")]

    def set_pick(self, slug: str, user: str, on: bool, note: str = "") -> None:
        if on:
            self._write("INSERT OR REPLACE INTO picks (slug, note, user, t) VALUES (?, ?, ?, ?)",
                        (slug, " ".join((note or "").split())[:280], user, int(time.time())))
        else:
            self._write("DELETE FROM picks WHERE slug = ?", (slug,))
