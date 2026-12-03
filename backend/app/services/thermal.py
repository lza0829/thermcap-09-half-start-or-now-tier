from __future__ import annotations
import sqlite3
from app.services.common import TIERS, now

# 半烫收口听法：只许「听起档」或「听现档」其一，且起半烫时锁定，收口不得翻听。
HALF_LISTEN_OPTIONS = ("起档", "现档")

# 半烫列表/烫核里的档位标注：贴档位探温，档位取自所听口径。
# 起档口径下现档只做旁证；现档口径下现档即判据。


def active_board_id(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT id FROM boards WHERE active='是' LIMIT 1").fetchone()
    if not row:
        raise RuntimeError("无活动板芯")
    return int(row["id"])


def get_tier(conn: sqlite3.Connection, board_id: int) -> str:
    row = conn.execute("SELECT tier FROM tier_state WHERE board_id=?", (board_id,)).fetchone()
    return row["tier"] if row else "全速"


def get_budget(conn: sqlite3.Connection, board_id: int) -> tuple[int, int]:
    row = conn.execute("SELECT points_left, points_cap FROM budget WHERE board_id=?", (board_id,)).fetchone()
    return (int(row["points_left"]), int(row["points_cap"])) if row else (0, 0)


def get_rules(conn: sqlite3.Connection) -> sqlite3.Row:
    return conn.execute("SELECT * FROM rules WHERE id=1").fetchone()


def max_probe_c(conn: sqlite3.Connection, board_id: int) -> float:
    row = conn.execute(
        "SELECT MAX(celsius) AS c FROM probes WHERE board_id=? AND alive='是'",
        (board_id,),
    ).fetchone()
    return float(row["c"] or 0.0)


def add_event(conn: sqlite3.Connection, board_id: int, kind: str, detail: str = "") -> None:
    conn.execute(
        "INSERT INTO events(board_id, kind, detail, at) VALUES (?,?,?,?)",
        (board_id, kind, detail, now()),
    )


def set_tier(conn: sqlite3.Connection, board_id: int, tier: str, detail: str) -> None:
    if tier not in TIERS:
        raise ValueError("未知档位")
    conn.execute(
        "INSERT INTO tier_state(board_id, tier, at) VALUES (?,?,?) "
        "ON CONFLICT(board_id) DO UPDATE SET tier=excluded.tier, at=excluded.at",
        (board_id, tier, now()),
    )
    add_event(conn, board_id, "改档", f"{tier}|{detail}")
    # 半烫在途期间任何改档都记入「中途档名」，升档不得被温规改阈冒充。
    note_mid_tier(conn, board_id)


def refresh_verify(conn: sqlite3.Connection, board_id: int) -> None:
    tier = get_tier(conn, board_id)
    left, cap = get_budget(conn, board_id)
    c = max_probe_c(conn, board_id)
    cool = conn.execute("SELECT remain_sec, forced, fan FROM cool_state WHERE board_id=?", (board_id,)).fetchone()
    proj = f"档位={tier};探温最高={c:.1f};预算={left}/{cap};冷却秒={cool['remain_sec'] if cool else 0};急冷={cool['forced'] if cool else '否'}"
    conn.execute("DELETE FROM verify_proj WHERE board_id=?", (board_id,))
    conn.execute(
        "INSERT INTO verify_proj(board_id, kind, projection, at) VALUES (?,?,?,?)",
        (board_id, "综合", proj, now()),
    )


def maybe_auto_tier(conn: sqlite3.Connection, board_id: int) -> None:
    rules = get_rules(conn)
    if rules and rules["frozen"] == "是":
        return
    c = max_probe_c(conn, board_id)
    cur = get_tier(conn, board_id)
    up = float(rules["up_celsius"])
    down = float(rules["down_celsius"])
    # simple ladder by temperature
    if c >= up + 15 and cur != "停写":
        set_tier(conn, board_id, "停写", f"高温{c:.1f}")
    elif c >= up + 5 and cur in ("全速", "降频"):
        set_tier(conn, board_id, "只读", f"高温{c:.1f}")
    elif c >= up and cur == "全速":
        set_tier(conn, board_id, "降频", f"过阈{c:.1f}")
    elif c <= down and cur != "全速":
        cool = conn.execute("SELECT remain_sec FROM cool_state WHERE board_id=?", (board_id,)).fetchone()
        if cool and int(cool["remain_sec"]) <= 0:
            set_tier(conn, board_id, "全速", f"冷却后{c:.1f}")


def get_half_listen(conn: sqlite3.Connection) -> str:
    rules = get_rules(conn)
    val = rules["half_listen"] if rules else "起档"
    return val if val in HALF_LISTEN_OPTIONS else "起档"


def set_half_listen(conn: sqlite3.Connection, listen: str) -> None:
    if listen not in HALF_LISTEN_OPTIONS:
        raise ValueError("未知半烫听法")
    conn.execute("UPDATE rules SET half_listen=? WHERE id=1", (listen,))


def tier_rank(tier: str) -> int:
    try:
        return TIERS.index(tier)
    except ValueError:
        return -1


def is_writeable_tier(tier: str) -> bool:
    """许写口径：只读、停写都拒写；全速、降频可写。"""
    return tier in ("全速", "降频")


def note_mid_tier(conn: sqlite3.Connection, board_id: int) -> None:
    """记下半烫在途期间的最高现档，作为「中途档名」旁证。"""
    tier = get_tier(conn, board_id)
    rows = conn.execute(
        "SELECT id, tier_mid FROM inflight WHERE board_id=? AND state='在途'", (board_id,)
    ).fetchall()
    for row in rows:
        prev = row["tier_mid"] or ""
        if prev and tier_rank(prev) >= tier_rank(tier):
            continue
        conn.execute("UPDATE inflight SET tier_mid=? WHERE id=?", (tier, row["id"]))


def inflight_count(conn: sqlite3.Connection, board_id: int) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS c FROM inflight WHERE board_id=? AND state='在途'", (board_id,)
    ).fetchone()
    return int(row["c"])
