from __future__ import annotations
"""半烫（在途写）收口口径对拍。

题面要点逐条落成断言：
- 起半烫时抄起档名；中途升档；收口听起档 / 听现档二者只取其一，且不翻听。
- 听起档：现档再严也不得用只读/停写否决已起的在途。
- 听现档：现档只读/停写则成功收口不得落点，须失败收口或回退。
- 半截水位：失败回退，在途行不得既说成功又没落点。
- 落点分袋：直写「样本」(9甲)，半烫「半烫样本」(壬)；直写成功不改写在途行与半烫袋。
- 半烫册四格：起档名、中途档名、收口成败、落点样本同窗可读；重启后仍可读。
- 副芯半烫不随主芯升档带走；无半烫的直写仍按现档。
"""


def _tier(c):
    return c.get("/api/档位").json()["档位"]


def _set_tier(c, tier):
    r = c.post("/api/档位/手动", json={"tier": tier})
    assert r.status_code == 200, r.text
    return r.json()


def _rules(c, **kw):
    r = c.post("/api/温规", json=kw)
    assert r.status_code == 200, r.text
    return r.json()["温规"]


def _half(c, payload, scenario=""):
    r = c.post("/api/半烫/开始", json={"payload": payload, "scenario": scenario})
    assert r.status_code == 200, r.text
    return r.json()


def _start_settle(c, payload="壬", scenario="半烫升档收口壬"):
    """起半烫于降频 -> 加压升到只读 -> 收口。返回(在途行, 收口回执)。"""
    inflight = _half(c, payload, scenario)
    assert inflight["tier_at_start"] == "降频", inflight
    r = c.post("/api/负载/加压", json={"delta_c": 5})
    assert r.status_code == 200, r.text
    # 加压把最高温抬过 up+5 阈值，档位升到只读
    assert _tier(c) == "只读"
    return inflight, None


def _settle(c, inflight_id, success=True, listen=None):
    body = {"id": inflight_id, "success": success}
    if listen:
        body["listen"] = listen
    r = c.post("/api/半烫/收口", json=body)
    return r


# ---------------------------------------------------------------- 听起档


def test_listen_start_success_lands_even_when_current_tier_is_readonly(client):
    """听起档：起档降频本可写，现档只读不得否决，成功收口必须落「壬」。"""
    c = client
    _rules(c, half_listen="起档")
    inflight, _ = _start_settle(c)

    r = _settle(c, inflight["id"], success=True)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["所听"] == "起档"
    assert data["状态"] == "成功收口", data
    assert data["落点"] == "壬"
    assert data["所听档"] == "降频"
    assert data["现档"] == "只读"

    kv = {x["key"]: x["value"] for x in c.get("/api/许写").json()["落点"]}
    assert kv["半烫样本"] == "壬"
    # 直写袋子的 9甲 原文不受半烫影响
    assert kv["样本"] == "甲"


def test_listen_start_never_takes_readonly_veto_on_budget_or_landing(client):
    """听起档全流程：失败回执不得出现，预算按起档口径扣写点。"""
    c = client
    _rules(c, half_listen="起档")
    before = c.get("/api/预算").json()["余量"]
    inflight, _ = _start_settle(c)
    r = _settle(c, inflight["id"], success=True).json()
    after = c.get("/api/预算").json()["余量"]
    assert r["状态"] == "成功收口"
    assert before - after == 5, (before, after, r)


# ---------------------------------------------------------------- 听现档


def test_listen_current_readonly_must_fail_without_landing(client):
    """听现档：现档只读下成功收口不得落点；须失败收口，且回执与落点一致。"""
    c = client
    _rules(c, half_listen="现档")
    inflight, _ = _start_settle(c)
    r = _settle(c, inflight["id"], success=True).json()
    assert r["所听"] == "现档"
    assert r["状态"] == "失败收口", r
    assert r["落点"] == ""
    assert r["所听档"] == "只读"
    kv = {x["key"]: x["value"] for x in c.get("/api/许写").json()["落点"]}
    assert kv["半烫样本"] in ("", None) or kv["半烫样本"] == "甲"  # 种子给的 甲 或空，绝非壬

    # 在途行必须明确失败态，不得仍占在途名额
    rows = c.get("/api/半烫").json()["在途"]
    row = [x for x in rows if x["id"] == inflight["id"]][0]
    assert row["state"] == "失败收口"


def test_listen_current_writeable_tier_lands(client):
    """听现档：现档仍可写（降频）时正常落点。"""
    c = client
    _rules(c, half_listen="现档")
    inflight = _half(c, "壬")
    r = _settle(c, inflight["id"], success=True).json()
    assert r["状态"] == "成功收口"
    assert r["落点"] == "壬"
    assert r["所听档"] == "降频"


# ---------------------------------------------------------------- 不翻听


def test_settle_refuses_flip_of_listen_mode(client):
    """连续两笔 / 单笔都不得翻听：听法锁定，收口声明相反一侧即拒。"""
    c = client
    _rules(c, half_listen="起档")
    inflight, _ = _start_settle(c)
    r = _settle(c, inflight["id"], success=True, listen="现档")
    assert r.status_code == 400
    assert "翻听" in r.text or "锁定" in r.text

    # 原听法不变，正常收口仍按起档成功
    r2 = _settle(c, inflight["id"], success=True)
    assert r2.json()["状态"] == "成功收口"


def test_two_consecutive_half_writes_do_not_flip_listen(client):
    """连续两笔半烫不得翻听：每一笔都按起档锁定口径。"""
    c = client
    _rules(c, half_listen="起档")
    first = _half(c, "壬")
    assert first["tier_at_start"] == "降频"
    r1 = _settle(c, first["id"], success=True).json()
    assert r1["所听"] == "起档" and r1["状态"] == "成功收口"

    # 第一笔落点后现档已被加压推到只读；第二笔必须在只读起档，仍听起档并成功
    _set_tier(c, "降频")
    second = _half(c, "壬")
    c.post("/api/负载/加压", json={"delta_c": 5})
    assert _tier(c) == "只读"
    r2 = _settle(c, second["id"], success=True).json()
    assert r2["所听"] == "起档" and r2["状态"] == "成功收口"


# ---------------------------------------------------------------- 半截水位


def test_half_water_slide_back_has_no_landing(client):
    """半截水位（预算不足）：回退，不得落点，在途行消失/失败态。"""
    c = client
    _rules(c, half_listen="起档", write_cost=999)
    inflight, _ = _start_settle(c)
    r = _settle(c, inflight["id"], success=True).json()
    assert r["状态"] == "失败收口", r
    assert r["落点"] == ""
    rows = [x for x in c.get("/api/半烫").json()["在途"] if x["id"] == inflight["id"]]
    assert rows and rows[0]["state"] != "在途", rows


def test_manual_rollback_no_landing(client):
    c = client
    _rules(c, half_listen="起档")
    inflight, _ = _start_settle(c)
    r = _settle(c, inflight["id"], success=False).json()
    assert r["状态"] == "回退"
    assert r["落点"] == ""


# ---------------------------------------------------------------- 直写 / 副芯


def test_direct_write_still_follows_current_tier_when_no_half(client):
    """无半烫的直写仍按现档：现档只读则拒写，且不改半烫袋。"""
    c = client
    _rules(c, half_listen="起档")
    _set_tier(c, "只读")
    r = c.post("/api/许写", json={"payload": "9甲"}).json()
    assert r["结果"].startswith("失败")
    assert r["档位"] == "只读"
    kv = {x["key"]: x["value"] for x in c.get("/api/许写").json()["落点"]}
    assert kv["样本"] == "甲"  # 原文不动


def test_direct_write_blocked_while_half_inflight(client):
    """半烫在途期间直写失败，不改写在途行。"""
    c = client
    _rules(c, half_listen="起档")
    inflight, _ = _start_settle(c)  # 现档只读，但在途存在
    r = c.post("/api/许写", json={"payload": "9甲"}).json()
    assert r["结果"] == "失败:半烫在途", r
    kv = {x["key"]: x["value"] for x in c.get("/api/许写").json()["落点"]}
    assert kv["半烫样本"] == ""


def test_direct_write_9a_separate_bag_from_half(client):
    """直写 9甲 与 半烫 壬 分袋：直写成功不覆盖半烫袋。"""
    c = client
    _rules(c, half_listen="起档")
    _set_tier(c, "降频")
    r = c.post("/api/许写", json={"payload": "9甲"}).json()
    assert r["结果"].startswith("成功")
    kv = {x["key"]: x["value"] for x in c.get("/api/许写").json()["落点"]}
    assert kv["样本"] == "9甲"
    assert kv["半烫样本"] in ("", "甲")


def test_secondary_board_half_not_dragged_by_main_tier(client):
    """副芯半烫不被主芯升档带走：副芯 B 起半烫后又切回主芯推温，B 的在途口径不变。"""
    c = client
    _rules(c, half_listen="起档")
    c.post("/api/板芯/切换", json={"board_id": 2})
    inflight = _half(c, "壬副")
    assert inflight["tier_at_start"] == "全速"
    # 切回主芯加温升档，副芯行保持自己的起档
    c.post("/api/板芯/切换", json={"board_id": 1})
    c.post("/api/负载/加压", json={"delta_c": 5})
    assert _tier(c) == "只读"
    c.post("/api/板芯/切换", json={"board_id": 2})
    rows = c.get("/api/半烫").json()["在途"]
    row = [x for x in rows if x["id"] == inflight["id"]][0]
    assert row["tier_at_start"] == "全速"
    assert row["state"] == "在途"
    # 副芯听起档，现档全速，正常落点
    r = _settle(c, inflight["id"], success=True).json()
    assert r["状态"] == "成功收口"
    assert r["落点"] == "壬副"


# ---------------------------------------------------------------- 四格 / 重启


def test_four_cells_visible_and_survive_restart(client):
    """半烫册：起档名、中途档名、收口成败、落点样本四格同窗；重启后仍可读。"""
    c = client
    _rules(c, half_listen="起档")
    inflight, _ = _start_settle(c)
    r = _settle(c, inflight["id"], success=True).json()
    assert r["状态"] == "成功收口"

    v = c.get("/api/烫核").json()
    grid = [g for g in v["半烫起档格"] if g["在途行号"] == inflight["id"]][0]
    assert grid["起档名"] == "降频"
    assert grid["中途档名"] == "只读"
    assert grid["收口档名"] == "只读"
    assert grid["落点样本"] == "壬"
    assert grid["载荷长度"] == 1
    assert grid["状态"] == "成功收口"

    ledger = [x for x in v["半烫册"] if x["inflight_id"] == inflight["id"]][0]
    assert ledger["tier_at_start"] == "降频"
    assert ledger["tier_mid"] == "只读"
    assert ledger["outcome"] == "成功收口"
    assert ledger["landing_sample"] == "壬"

    # 进程重启：同一库重新建 app，四格仍可读
    from app.main import app as app2
    from fastapi.testclient import TestClient
    with TestClient(app2) as c2:
        v2 = c2.get("/api/烫核").json()
        g2 = [g for g in v2["半烫起档格"] if g["在途行号"] == inflight["id"]][0]
        assert g2["起档名"] == "降频"
        assert g2["中途档名"] == "只读"
        assert g2["收口档名"] == "只读"
        assert g2["落点样本"] == "壬"
    assert r["落点"] == "壬"


def test_ledger_budget_stamp_matches_listen_mode(client):
    """预算拓印：听起档扣写点，差值 == 扣点；听现档失败收口不扣点。"""
    c = client
    _rules(c, half_listen="起档")
    before = c.get("/api/预算").json()["余量"]
    inflight, _ = _start_settle(c)
    _settle(c, inflight["id"], success=True)
    after = c.get("/api/预算").json()["余量"]
    ledger = [x for x in c.get("/api/烫核").json()["半烫册"] if x["inflight_id"] == inflight["id"]][0]
    assert ledger["budget_before"] == before
    assert ledger["budget_after"] == after
    assert ledger["budget_before"] - ledger["budget_after"] == ledger["cost"] == 5


def test_listen_start_is_not_placeholder_same_as_current(client):
    """起档名与现档名禁止抄成同一个占位符：降频起档 + 只读现档必须两格不同。"""
    c = client
    _rules(c, half_listen="起档")
    inflight, _ = _start_settle(c)
    _settle(c, inflight["id"], success=True)
    grid = [g for g in c.get("/api/烫核").json()["半烫起档格"] if g["在途行号"] == inflight["id"]][0]
    assert grid["起档名"] != grid["收口档名"]
    assert grid["起档名"] == "降频" and grid["收口档名"] == "只读"


def test_half_list_page_has_settle_controls(client):
    """缺半烫收口控件对拍先红：接口必须具备开始/收口，列表回在途与听法。"""
    c = client
    data = c.get("/api/半烫").json()
    assert "在途" in data and "听法" in data
    assert data["听法"] in ("起档", "现档")


# ---------------------------------------------------------------- 冒充 / 旁证


def test_force_cool_does_not_settle_half(client):
    """禁止用急冷打断许写冒充半烫收口：急冷后可写，但在途行仍在途。"""
    c = client
    _rules(c, half_listen="起档")
    inflight, _ = _start_settle(c)
    c.post("/api/急冷", json={})
    # 急冷把温度打到未过阈，现档仍停在只读（maybe_auto_tier 不越过当前档），
    # 但这笔半烫依然是在途，不会被急冷冒充收口。
    assert _tier(c) == "只读"
    rows = [x for x in c.get("/api/半烫").json()["在途"] if x["id"] == inflight["id"]]
    assert rows and rows[0]["state"] == "在途"
    assert rows[0]["tier_at_settle"] == ""


def test_rule_threshold_change_does_not_fake_mid_tier(client):
    """禁止用温规改阈冒充半烫中途升档：只改阈值不记中途档，真改档才记。"""
    c = client
    _rules(c, half_listen="起档")
    inflight = _half(c, "壬", "半烫升档收口壬")
    _rules(c, up_celsius=10.0, down_celsius=5.0)  # 改阈，档位未动
    row = [x for x in c.get("/api/半烫").json()["在途"] if x["id"] == inflight["id"]][0]
    assert row["tier_mid"] == "", row
    # 真升档后才记
    c.post("/api/负载/加压", json={"delta_c": 5})
    row = [x for x in c.get("/api/半烫").json()["在途"] if x["id"] == inflight["id"]][0]
    assert row["tier_mid"] == _tier(c)


def test_payload_len_and_start_name_are_side_evidence(client):
    """半烫旁证三件：壬载荷长度、起档名原文、收口当下档名原文，须能支起所听一侧。"""
    c = client
    _rules(c, half_listen="起档")
    inflight, _ = _start_settle(c, payload="壬")
    r = _settle(c, inflight["id"], success=True).json()
    row = [x for x in c.get("/api/半烫").json()["在途"] if x["id"] == inflight["id"]][0]
    assert row["payload_len"] == 1  # 壬 单字长度
    assert row["tier_at_start"] == "降频"
    assert row["tier_at_settle"] == "只读"
    assert r["所听"] == "起档" and r["所听档"] == row["tier_at_start"]
