import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Verify() {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const load = () => api("/烫核").then(setData).catch((e) => setErr(String(e.message || e)));
  useEffect(() => { load(); }, []);

  const grid = data?.半烫起档格 || [];
  const ledger = data?.半烫册 || [];
  const inflight = data?.在途 || [];
  const direct = data?.直写落点 || {};

  return (
    <div>
      <h1>烫核</h1>
      <p className="lead">
        探温、档位、预算、冷却投影放一屏；半烫册四格（起档名 / 中途档名 / 收口成败 / 落点样本）同窗对开，
        直写 9甲 与半烫壬分袋，重启后可读。
      </p>
      {err && <div className="err">{err}</div>}
      <div className="grid">
        <div className="card"><h2>档位</h2><div className="metric">{data?.档位 ?? "-"}</div></div>
        <div className="card"><h2>最高℃</h2><div className="metric">{data?.最高?.toFixed?.(1) ?? "-"}</div></div>
        <div className="card"><h2>预算</h2><div className="metric">{data?.预算 ? `${data.预算[0]}/${data.预算[1]}` : "-"}</div></div>
        <div className="card"><h2>半烫听法</h2><div className="metric">{data?.听法 ?? "-"}</div></div>
        <div className="card"><h2>直写落点</h2><div className="metric">{direct.value ?? "-"}</div><div className="muted">{direct.key ?? "-"}</div></div>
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
        <h2>半烫册</h2>
        <table>
          <thead>
            <tr><th>在途行号</th><th>场景</th><th>载荷</th><th>听法</th><th>起档名</th><th>中途档名</th><th>收口档名</th><th>成败</th><th>落点样本</th><th>预算差</th></tr>
          </thead>
          <tbody>
            {ledger.length === 0 && <tr><td colSpan={10} className="muted">暂无</td></tr>}
            {ledger.map((l) => (
              <tr key={l.id}>
                <td>#{l.inflight_id}</td>
                <td>{l.scenario || "-"}</td>
                <td>{l.payload}</td>
                <td>{l.listen}</td>
                <td>{l.tier_at_start}</td>
                <td>{l.tier_mid || "-"}</td>
                <td>{l.tier_at_settle || "-"}</td>
                <td className={String(l.outcome).startsWith("成功") ? "ok" : "bad"}>{l.outcome}</td>
                <td>{l.landing_sample || "-"}</td>
                <td>{l.budget_before}→{l.budget_after}（{l.cost}）</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="card" style={{ marginTop: 12 }}>
        <h2>在途行载荷须等于壬</h2>
        <table>
          <thead><tr><th>行号</th><th>场景</th><th>载荷</th><th>长度</th><th>状态</th><th>起档</th><th>中途档</th></tr></thead>
          <tbody>
            {inflight.length === 0 && <tr><td colSpan={7} className="muted">暂无</td></tr>}
            {inflight.map((r) => (
              <tr key={r.id}>
                <td>#{r.id}</td>
                <td>{r.scenario || "-"}</td>
                <td>{r.payload}</td>
                <td>{r.payload_len}</td>
                <td className={r.state === "在途" ? "" : (r.state === "成功收口" ? "ok" : "bad")}>{r.state}</td>
                <td>{r.tier_at_start}</td>
                <td>{r.tier_mid || "-"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="card" style={{ marginTop: 12 }}>
        <h2>投影</h2>
        <table>
          <thead><tr><th>种类</th><th>投影</th><th>时间</th></tr></thead>
          <tbody>
            {(data?.投影 || []).map((r) => (
              <tr key={r.id}><td>{r.kind}</td><td>{r.projection}</td><td>{r.at}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="row"><button onClick={load}>刷新烫核</button></div>
    </div>
  );
}
