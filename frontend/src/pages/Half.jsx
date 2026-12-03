import React, { useEffect, useState } from "react";
import { api } from "../api";

const LISTEN_OPTIONS = ["起档", "现档"];

export default function Half() {
  const [data, setData] = useState(null);
  const [verify, setVerify] = useState(null);
  const [payload, setPayload] = useState("壬");
  const [scenario, setScenario] = useState("半烫升档收口壬");
  const [listenSel, setListenSel] = useState("");
  const [last, setLast] = useState(null);
  const [err, setErr] = useState("");

  const load = async () => {
    try {
      const [d, v] = await Promise.all([api("/半烫"), api("/烫核")]);
      setData(d);
      setVerify(v);
      if (!listenSel) setListenSel(d.听法);
    } catch (e) {
      setErr(String(e.message || e));
    }
  };
  useEffect(() => { load(); }, []);

  const saveListen = async (listen) => {
    setErr("");
    try {
      await api("/半烫/听法", { method: "POST", body: JSON.stringify({ listen }) });
      setListenSel(listen);
      await load();
    } catch (e) {
      setErr(String(e.message || e));
    }
  };

  const start = async () => {
    setErr("");
    try {
      const r = await api("/半烫/开始", {
        method: "POST",
        body: JSON.stringify({ payload, scenario }),
      });
      setLast({ 动作: "起半烫", ...r });
      await load();
    } catch (e) {
      setErr(String(e.message || e));
    }
  };

  const finish = async (id, success, listen) => {
    setErr("");
    try {
      const r = await api("/半烫/收口", {
        method: "POST",
        body: JSON.stringify({ id, success, listen }),
      });
      setLast({ 动作: success ? "成功收口" : "回退", ...r });
      await load();
    } catch (e) {
      setErr(String(e.message || e));
    }
  };

  const rows = data?.在途 || [];
  const live = rows.filter((r) => r.state === "在途");
  const startDisabled = live.length > 0;
  const grid = verify?.半烫起档格 || [];
  const ledger = verify?.半烫册 || [];
  const direct = verify?.直写落点 || {};

  return (
    <div>
      <h1>半烫</h1>
      <p className="lead">
        降档过程中的在途写。收口只听一侧：<b>听起档</b> 按起半烫时锁定的降频口径，现档再严也不否决；
        <b>听现档</b> 按收口当下档位，只读/停写则成功收口不得落点。听法起档锁定，收口不得翻听。
      </p>
      {err && <div className="err">{err}</div>}

      <div className="card">
        <h2>收口听法</h2>
        <div className="row">
          {LISTEN_OPTIONS.map((o) => (
            <button key={o} className={data?.听法 === o ? "primary" : ""} onClick={() => saveListen(o)}>
              {o}
            </button>
          ))}
          <span className="muted">当前温规听法：{data?.听法 ?? "-"} · 现档 {data?.现档 ?? "-"} · 最高 {data?.最高?.toFixed?.(1) ?? "-"}℃</span>
        </div>
      </div>

      <div className="row">
        <input value={payload} onChange={(e) => setPayload(e.target.value)} placeholder="载荷（壬）" />
        <input value={scenario} onChange={(e) => setScenario(e.target.value)} placeholder="场景名" />
        <button className="primary" onClick={start} disabled={startDisabled}>起半烫</button>
        <button onClick={load}>刷新</button>
      </div>
      {startDisabled && <div className="muted">已有一笔在途，先收口才能再起。连续两笔各自锁自己的听法，不得翻听。</div>}

      {last && (
        <div className="card">
          <h2>最近回执</h2>
          <div className={String(last.状态).startsWith("成功") ? "ok" : "bad"}>{last.动作} · {last.状态}</div>
          <div className="muted">
            所听 {last.所听} · 所听档 {last.所听档} · 起档 {last.起档 ?? "-"} · 现档 {last.现档 ?? "-"} · 落点 {last.落点 || "无"} · 预算余 {last.预算余 ?? "-"}
          </div>
        </div>
      )}

      <div className="card" style={{ marginTop: 12 }}>
        <h2>在途</h2>
        <table>
          <thead>
            <tr>
              <th>行号</th><th>场景</th><th>载荷</th><th>长度</th><th>状态</th>
              <th>起档</th><th>中途档</th><th>所听</th><th>所听档</th><th>现档</th><th>落点</th><th>操作</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 && <tr><td colSpan={12} className="muted">无在途行</td></tr>}
            {rows.map((r) => (
              <tr key={r.id}>
                <td>{r.id}</td>
                <td>{r.scenario || "-"}</td>
                <td>{r.payload}</td>
                <td>{r.payload_len}</td>
                <td className={r.state === "在途" ? "" : (r.state === "成功收口" ? "ok" : "bad")}>{r.state}</td>
                <td>{r.tier_at_start}</td>
                <td>{r.tier_mid || "-"}</td>
                <td>{r.listen}</td>
                <td className={r.所听档拒写 ? "bad" : ""}>{r.所听档}</td>
                <td>{r.现档}</td>
                <td>{r.landed_sample || "-"}</td>
                <td>
                  {r.state === "在途" && (
                    <>
                      <button onClick={() => finish(r.id, true, r.listen)}>成功收口</button>{" "}
                      <button onClick={() => finish(r.id, false, r.listen)}>回退</button>
                    </>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="card" style={{ marginTop: 12 }}>
        <h2>起档 / 收口档入格</h2>
        <table>
          <thead>
            <tr>
              <th>在途行号</th><th>起档名</th><th>中途档名</th><th>收口档名</th>
              <th>收口成败</th><th>落点样本</th><th>预算前→后</th><th>扣点</th><th>载荷长度</th>
            </tr>
          </thead>
          <tbody>
            {grid.length === 0 && <tr><td colSpan={9} className="muted">暂无</td></tr>}
            {grid.map((g) => (
              <tr key={g.在途行号}>
                <td>#{g.在途行号}</td>
                <td>{g.起档名}</td>
                <td>{g.中途档名 || "-"}</td>
                <td>{g.收口档名 || "-"}</td>
                <td className={String(g.状态).startsWith("成功") ? "ok" : "bad"}>{g.状态}</td>
                <td>{g.落点样本 || "-"}</td>
                <td>{g.预算前}→{g.预算后}</td>
                <td>{g.扣点}</td>
                <td>{g.载荷长度}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="card" style={{ marginTop: 12 }}>
        <h2>半烫册 9 独占</h2>
        <div className="muted">
          直写 9甲 另袋：<b>{direct.value ?? "-"}</b>（键 {direct.key ?? "-"}）。半烫落「半烫样本」，直写落「样本」，互不覆盖。
        </div>
        <table style={{ marginTop: 8 }}>
          <thead>
            <tr><th>在途行号</th><th>场景</th><th>载荷</th><th>起档名</th><th>中途档名</th><th>收口档名</th><th>成败</th><th>落点样本</th><th>听法</th><th>预算差</th></tr>
          </thead>
          <tbody>
            {ledger.length === 0 && <tr><td colSpan={10} className="muted">暂无</td></tr>}
            {ledger.map((l) => (
              <tr key={l.id}>
                <td>#{l.inflight_id}</td>
                <td>{l.scenario || "-"}</td>
                <td>{l.payload}</td>
                <td>{l.tier_at_start}</td>
                <td>{l.tier_mid || "-"}</td>
                <td>{l.tier_at_settle || "-"}</td>
                <td className={String(l.outcome).startsWith("成功") ? "ok" : "bad"}>{l.outcome}</td>
                <td>{l.landing_sample || "-"}</td>
                <td>{l.listen}</td>
                <td>{l.budget_before}→{l.budget_after}（{l.cost}）</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
