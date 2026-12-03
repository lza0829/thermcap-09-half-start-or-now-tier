from __future__ import annotations
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app.db import db
from app.services.common import now, row_dict
from app.services import thermal as th

router = APIRouter()

# 落点分袋：直写落「样本」，半烫收口落「半烫样本」。直写成功不得改写半烫袋与在途行。
DIRECT_SAMPLE_KEY = "样本"
HALF_SAMPLE_KEY = "半烫样本"


class WriteIn(BaseModel):
    payload: str = Field(min_length=1, max_length=64)


class LoadIn(BaseModel):
    delta_c: float = 8.0


class CoolTickIn(BaseModel):
    seconds: int = 5


class RulesIn(BaseModel):
    up_celsius: float | None = None
    down_celsius: float | None = None
    cool_seconds: int | None = None
    write_cost: int | None = None
    frozen: str | None = None
    half_listen: str | None = None


class TierIn(BaseModel):
    tier: str


class BoardIn(BaseModel):
    board_id: int


class InflightIn(BaseModel):
    payload: str = Field(min_length=1, max_length=64)
    scenario: str = Field(default="", max_length=64)


class InflightFinishIn(BaseModel):
    id: int
    success: bool = True
    # 只用于声明调用方期望的听法；与起半烫时锁定不一致将被拒，禁止收口翻听。
    listen: str | None = None


class HalfListenIn(BaseModel):
    listen: str


@router.get("/探温")
def list_probes():
    with db() as conn:
        bid = th.active_board_id(conn)
        rows = conn.execute(
            "SELECT * FROM probes WHERE board_id=? ORDER BY id", (bid,)
        ).fetchall()
        return {"板芯": bid, "探头": [row_dict(r) for r in rows], "最高": th.max_probe_c(conn, bid)}


@router.get("/档位")
def get_tier():
    with db() as conn:
        bid = th.active_board_id(conn)
        return {"板芯": bid, "档位": th.get_tier(conn, bid)}


@router.post("/档位/手动")
def set_tier_manual(body: TierIn):
    with db() as conn:
        bid = th.active_board_id(conn)
        rules = th.get_rules(conn)
        if rules and rules["frozen"] == "是":
            raise HTTPException(400, "温规已冻结，拒手动改档")
        th.set_tier(conn, bid, body.tier, "手动")
        th.refresh_verify(conn, bid)
        return {"板芯": bid, "档位": body.tier}


@router.get("/许写")
def list_writes():
    with db() as conn:
        bid = th.active_board_id(conn)
        rows = conn.execute(
            "SELECT * FROM write_log WHERE board_id=? ORDER BY id DESC LIMIT 30", (bid,)
        ).fetchall()
        kv = conn.execute(
            "SELECT key, value FROM store_kv WHERE board_id=?", (bid,)
        ).fetchall()
        return {"板芯": bid, "回执": [row_dict(r) for r in rows], "落点": [row_dict(r) for r in kv]}


@router.post("/许写")
def do_write(body: WriteIn):
    with db() as conn:
        bid = th.active_board_id(conn)
        tier = th.get_tier(conn, bid)
        left, _cap = th.get_budget(conn, bid)
        rules = th.get_rules(conn)
        cost = int(rules["write_cost"]) if rules else 5
        result = "成功"
        if th.inflight_count(conn, bid):
            # 半烫在途期间直写等收口，不得挤占或改写半烫在途行。优先于档位判据。
            result = "失败:半烫在途"
        elif tier == "停写":
            result = "失败:停写档"
        elif tier == "只读":
            result = "失败:只读档拒写"
        elif left < cost:
            result = "失败:预算不足"
        else:
            left2 = left - cost
            conn.execute(
                "UPDATE budget SET points_left=? WHERE board_id=?", (left2, bid)
            )
            conn.execute(
                "INSERT INTO store_kv(board_id, key, value) VALUES (?,?,?) "
                "ON CONFLICT(board_id, key) DO UPDATE SET value=excluded.value",
                (bid, DIRECT_SAMPLE_KEY, body.payload),
            )
            left = left2
        conn.execute(
            "INSERT INTO write_log(board_id, payload, result, tier_seen, budget_after, at) "
            "VALUES (?,?,?,?,?,?)",
            (bid, body.payload, result, tier, left if result.startswith("成功") else left, now()),
        )
        th.add_event(conn, bid, "许写", f"{result}|{body.payload}")
        th.refresh_verify(conn, bid)
        return {"结果": result, "档位": tier, "预算余": left}


@router.get("/负载")
def list_load():
    with db() as conn:
        bid = th.active_board_id(conn)
        rows = conn.execute(
            "SELECT * FROM load_log WHERE board_id=? ORDER BY id DESC LIMIT 30", (bid,)
        ).fetchall()
        return {"板芯": bid, "记录": [row_dict(r) for r in rows]}


@router.post("/负载/加压")
def load_up(body: LoadIn):
    with db() as conn:
        bid = th.active_board_id(conn)
        delta = float(body.delta_c)
        conn.execute(
            "UPDATE probes SET celsius = celsius + ?, at=? WHERE board_id=? AND alive='是'",
            (delta, now(), bid),
        )
        conn.execute(
            "INSERT INTO load_log(board_id, action, delta_c, result, at) VALUES (?,?,?,?,?)",
            (bid, "加压", delta, "成功", now()),
        )
        th.add_event(conn, bid, "加压", f"+{delta}")
        th.maybe_auto_tier(conn, bid)
        # start cool clock if heated
        cool_sec = int(th.get_rules(conn)["cool_seconds"])
        conn.execute(
            "UPDATE cool_state SET remain_sec=? WHERE board_id=?", (cool_sec, bid)
        )
        th.refresh_verify(conn, bid)
        return {"最高": th.max_probe_c(conn, bid), "档位": th.get_tier(conn, bid)}


@router.post("/负载/卸压")
def load_down(body: LoadIn):
    with db() as conn:
        bid = th.active_board_id(conn)
        delta = abs(float(body.delta_c))
        conn.execute(
            "UPDATE probes SET celsius = MAX(20.0, celsius - ?), at=? WHERE board_id=? AND alive='是'",
            (delta, now(), bid),
        )
        conn.execute(
            "INSERT INTO load_log(board_id, action, delta_c, result, at) VALUES (?,?,?,?,?)",
            (bid, "卸压", -delta, "成功", now()),
        )
        th.add_event(conn, bid, "卸压", f"-{delta}")
        th.maybe_auto_tier(conn, bid)
        th.refresh_verify(conn, bid)
        return {"最高": th.max_probe_c(conn, bid), "档位": th.get_tier(conn, bid)}


@router.get("/冷却")
def get_cool():
    with db() as conn:
        bid = th.active_board_id(conn)
        row = conn.execute("SELECT * FROM cool_state WHERE board_id=?", (bid,)).fetchone()
        return {"板芯": bid, "冷却": row_dict(row)}


@router.post("/冷却/滴答")
def cool_tick(body: CoolTickIn):
    with db() as conn:
        bid = th.active_board_id(conn)
        row = conn.execute("SELECT remain_sec FROM cool_state WHERE board_id=?", (bid,)).fetchone()
        remain = max(0, int(row["remain_sec"]) - max(0, int(body.seconds)))
        conn.execute("UPDATE cool_state SET remain_sec=? WHERE board_id=?", (remain, bid))
        # also gently cool temperature
        conn.execute(
            "UPDATE probes SET celsius = MAX(20.0, celsius - ?), at=? WHERE board_id=? AND alive='是'",
            (max(1.0, body.seconds * 0.4), now(), bid),
        )
        th.maybe_auto_tier(conn, bid)
        th.add_event(conn, bid, "冷却滴答", f"剩余{remain}")
        th.refresh_verify(conn, bid)
        return {"剩余秒": remain, "档位": th.get_tier(conn, bid), "最高": th.max_probe_c(conn, bid)}


@router.get("/预算")
def get_budget():
    with db() as conn:
        bid = th.active_board_id(conn)
        left, cap = th.get_budget(conn, bid)
        return {"板芯": bid, "余量": left, "上限": cap}


@router.post("/预算/重置")
def reset_budget():
    with db() as conn:
        bid = th.active_board_id(conn)
        row = conn.execute("SELECT points_cap FROM budget WHERE board_id=?", (bid,)).fetchone()
        cap = int(row["points_cap"])
        conn.execute("UPDATE budget SET points_left=? WHERE board_id=?", (cap, bid))
        th.add_event(conn, bid, "预算重置", str(cap))
        th.refresh_verify(conn, bid)
        return {"余量": cap, "上限": cap}


@router.get("/板芯")
def list_boards():
    with db() as conn:
        rows = conn.execute("SELECT * FROM boards ORDER BY id").fetchall()
        return {"板芯": [row_dict(r) for r in rows]}


@router.post("/板芯/切换")
def switch_board(body: BoardIn):
    with db() as conn:
        exists = conn.execute("SELECT id FROM boards WHERE id=?", (body.board_id,)).fetchone()
        if not exists:
            raise HTTPException(404, "板芯不存在")
        conn.execute("UPDATE boards SET active='否'")
        conn.execute("UPDATE boards SET active='是' WHERE id=?", (body.board_id,))
        th.add_event(conn, body.board_id, "切板芯", "")
        th.refresh_verify(conn, body.board_id)
        return {"当前": body.board_id}


@router.get("/温规")
def get_rules():
    with db() as conn:
        return {"温规": row_dict(th.get_rules(conn))}


@router.post("/温规")
def set_rules(body: RulesIn):
    with db() as conn:
        cur = th.get_rules(conn)
        if cur and cur["frozen"] == "是" and body.frozen != "否":
            # allow unfreeze
            if body.up_celsius is not None or body.down_celsius is not None or body.cool_seconds is not None or body.write_cost is not None:
                raise HTTPException(400, "冻结中拒改阈值")
        fields = []
        vals = []
        for k in ("up_celsius", "down_celsius", "cool_seconds", "write_cost", "frozen", "half_listen"):
            v = getattr(body, k)
            if v is not None:
                fields.append(f"{k}=?")
                vals.append(v)
        if not fields:
            raise HTTPException(400, "无改动")
        if body.half_listen is not None and body.half_listen not in th.HALF_LISTEN_OPTIONS:
            raise HTTPException(400, "未知半烫听法")
        conn.execute(f"UPDATE rules SET {', '.join(fields)} WHERE id=1", vals)
        bid = th.active_board_id(conn)
        th.add_event(conn, bid, "改温规", ",".join(fields))
        th.refresh_verify(conn, bid)
        return {"温规": row_dict(th.get_rules(conn))}


@router.get("/烫迹")
def list_events():
    with db() as conn:
        bid = th.active_board_id(conn)
        rows = conn.execute(
            "SELECT * FROM events WHERE board_id=? ORDER BY id DESC LIMIT 50", (bid,)
        ).fetchall()
        return {"板芯": bid, "事件": [row_dict(r) for r in rows]}


@router.get("/半烫册")
def list_half_ledger():
    with db() as conn:
        bid = th.active_board_id(conn)
        rows = conn.execute(
            "SELECT * FROM half_ledger WHERE board_id=? ORDER BY id DESC LIMIT 50", (bid,)
        ).fetchall()
        return {"板芯": bid, "听法": th.get_half_listen(conn), "册": [row_dict(r) for r in rows]}


@router.post("/半烫/听法")
def set_half_listen(body: HalfListenIn):
    with db() as conn:
        if body.listen not in th.HALF_LISTEN_OPTIONS:
            raise HTTPException(400, "未知半烫听法")
        th.set_half_listen(conn, body.listen)
        bid = th.active_board_id(conn)
        th.add_event(conn, bid, "半烫听法", body.listen)
        return {"听法": th.get_half_listen(conn)}


@router.get("/半烫")
def list_inflight():
    with db() as conn:
        bid = th.active_board_id(conn)
        rows = conn.execute(
            "SELECT * FROM inflight WHERE board_id=? ORDER BY id DESC", (bid,)
        ).fetchall()
        tier_now = th.get_tier(conn, bid)
        items = []
        for r in rows:
            d = row_dict(r)
            # 半烫列表贴档位探温：所听口径的档位决定这笔能否落点。
            listen = d.get("listen") or th.get_half_listen(conn)
            judged_tier = d["tier_at_start"] if listen == "起档" else tier_now
            d["所听"] = listen
            d["所听档"] = judged_tier
            d["现档"] = tier_now
            d["所听档拒写"] = not th.is_writeable_tier(judged_tier)
            items.append(d)
        return {
            "板芯": bid,
            "在途": items,
            "听法": th.get_half_listen(conn),
            "现档": tier_now,
            "最高": th.max_probe_c(conn, bid),
        }


@router.post("/半烫/开始")
def inflight_start(body: InflightIn):
    with db() as conn:
        bid = th.active_board_id(conn)
        tier = th.get_tier(conn, bid)
        cur = conn.execute(
            "SELECT id FROM inflight WHERE board_id=? AND state='在途' LIMIT 1", (bid,)
        ).fetchone()
        if cur:
            raise HTTPException(400, "已有半烫在途")
        listen = th.get_half_listen(conn)
        left, _cap = th.get_budget(conn, bid)
        conn.execute(
            "INSERT INTO inflight(board_id, payload, state, tier_at_start, at, listen, "
            "payload_len, budget_before, scenario) VALUES (?,?,?,?,?,?,?,?,?)",
            (bid, body.payload, "在途", tier, now(), listen, len(body.payload), left, body.scenario),
        )
        th.add_event(conn, bid, "半烫开始", f"{body.payload}|起档{tier}|听{listen}")
        th.refresh_verify(conn, bid)
        row = conn.execute(
            "SELECT * FROM inflight WHERE board_id=? AND state='在途'", (bid,)
        ).fetchone()
        return row_dict(row)


@router.post("/半烫/收口")
def inflight_finish(body: InflightFinishIn):
    with db() as conn:
        bid = th.active_board_id(conn)
        row = conn.execute("SELECT * FROM inflight WHERE id=?", (body.id,)).fetchone()
        if not row or row["board_id"] != bid:
            raise HTTPException(404, "半烫行不存在")
        if row["state"] != "在途":
            raise HTTPException(400, "非在途")
        # 听法在起半烫时锁定；收口只许沿同一侧贯到底，翻听即拒。
        listen = row["listen"] or th.get_half_listen(conn)
        if body.listen and body.listen != listen:
            raise HTTPException(400, f"收口听法须沿起档锁定的「{listen}」，禁止翻听")
        tier_now = th.get_tier(conn, bid)
        tier_start = row["tier_at_start"]
        judged = tier_start if listen == "起档" else tier_now
        if body.success:
            # 判据档位是唯一的：听起档则现档再严也不否决；听现档则严档下必须失败。
            if not th.is_writeable_tier(judged):
                state = "失败收口"
                detail = f"所听{listen}档{judged}拒写|现档{tier_now}"
                landed = ""
                left_after = th.get_budget(conn, bid)[0]
                cost = 0
            else:
                left, _cap = th.get_budget(conn, bid)
                rules = th.get_rules(conn)
                cost = int(rules["write_cost"]) if rules else 5
                if left < cost:
                    state = "失败收口"
                    detail = f"所听{listen}档{judged}本可写但预算不足"
                    landed = ""
                    left_after = left
                    cost = 0
                else:
                    left_after = left - cost
                    conn.execute(
                        "UPDATE budget SET points_left=? WHERE board_id=?", (left_after, bid)
                    )
                    # 半烫落自己的袋，直写袋「样本」原文不动。
                    conn.execute(
                        "INSERT INTO store_kv(board_id, key, value) VALUES (?,?,?) "
                        "ON CONFLICT(board_id, key) DO UPDATE SET value=excluded.value",
                        (bid, HALF_SAMPLE_KEY, row["payload"]),
                    )
                    state = "成功收口"
                    detail = f"听{listen}|起档{tier_start}|现档{tier_now}->落{judged}"
                    landed = row["payload"]
        else:
            state = "回退"
            detail = f"主动回退|听{listen}"
            landed = ""
            cost = 0
            left_after = th.get_budget(conn, bid)[0]
        conn.execute(
            "UPDATE inflight SET state=?, tier_at_settle=?, budget_after=?, landed_sample=?, "
            "cost=?, detail=? WHERE id=?",
            (state, tier_now, left_after, landed, cost, detail, body.id),
        )
        # 半烫册：起档名、中途档名、收口成败、落点样本四格同窗。
        conn.execute(
            "INSERT INTO half_ledger(board_id, inflight_id, scenario, payload, payload_len, listen, "
            "tier_at_start, tier_mid, tier_at_settle, outcome, landing_sample, budget_before, "
            "budget_after, cost, detail, at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                bid, body.id, row["scenario"] or "", row["payload"], row["payload_len"] or len(row["payload"]),
                listen, tier_start, row["tier_mid"] or "", tier_now, state, landed,
                row["budget_before"], left_after, cost, detail, now(),
            ),
        )
        th.add_event(conn, bid, "半烫收口", f"{state}|{detail}")
        th.refresh_verify(conn, bid)
        return {
            "状态": state,
            "说明": detail,
            "所听": listen,
            "所听档": judged,
            "起档": tier_start,
            "现档": tier_now,
            "落点": landed,
            "预算余": left_after,
            "在途": False,
        }


@router.get("/烫核")
def get_verify():
    with db() as conn:
        bid = th.active_board_id(conn)
        th.refresh_verify(conn, bid)
        rows = conn.execute(
            "SELECT * FROM verify_proj WHERE board_id=? ORDER BY id", (bid,)
        ).fetchall()
        ledger = conn.execute(
            "SELECT * FROM half_ledger WHERE board_id=? ORDER BY id DESC LIMIT 20", (bid,)
        ).fetchall()
        inflight = conn.execute(
            "SELECT * FROM inflight WHERE board_id=? ORDER BY id DESC", (bid,)
        ).fetchall()
        rules = th.get_rules(conn)
        return {
            "板芯": bid,
            "投影": [row_dict(r) for r in rows],
            "档位": th.get_tier(conn, bid),
            "最高": th.max_probe_c(conn, bid),
            "预算": th.get_budget(conn, bid),
            "半烫册": [row_dict(r) for r in ledger],
            "在途": [row_dict(r) for r in inflight],
            "听法": th.get_half_listen(conn),
            "半烫起档格": [
                {
                    "在途行号": r["id"],
                    "载荷长度": r["payload_len"],
                    "起档名": r["tier_at_start"],
                    "中途档名": r["tier_mid"],
                    "收口档名": r["tier_at_settle"],
                    "落点样本": r["landed_sample"],
                    "状态": r["state"],
                    "预算前": r["budget_before"],
                    "预算后": r["budget_after"],
                    "扣点": r["cost"],
                }
                for r in inflight
            ],
            "直写落点": row_dict(
                conn.execute(
                    "SELECT * FROM store_kv WHERE board_id=? AND key=?", (bid, DIRECT_SAMPLE_KEY)
                ).fetchone()
            ),
            "温规": row_dict(rules),
        }


@router.get("/急冷")
def get_force_cool():
    with db() as conn:
        bid = th.active_board_id(conn)
        row = conn.execute("SELECT * FROM cool_state WHERE board_id=?", (bid,)).fetchone()
        return {"板芯": bid, "急冷": row_dict(row)}


@router.post("/急冷")
def force_cool():
    with db() as conn:
        bid = th.active_board_id(conn)
        conn.execute(
            "UPDATE cool_state SET remain_sec=0, forced='是', fan='强风' WHERE board_id=?",
            (bid,),
        )
        conn.execute(
            "UPDATE probes SET celsius = MAX(20.0, celsius - 20.0), at=? WHERE board_id=? AND alive='是'",
            (now(), bid),
        )
        th.maybe_auto_tier(conn, bid)
        th.add_event(conn, bid, "急冷", "强风")
        th.refresh_verify(conn, bid)
        return {
            "最高": th.max_probe_c(conn, bid),
            "档位": th.get_tier(conn, bid),
            "冷却": row_dict(
                conn.execute("SELECT * FROM cool_state WHERE board_id=?", (bid,)).fetchone()
            ),
        }
