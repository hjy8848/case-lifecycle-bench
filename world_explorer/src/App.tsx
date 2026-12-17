import { useEffect, useState } from "react";
import { Fields, Row, Section, Table, useApi, Value } from "./ui";

const NAV: [string, string][] = [
  ["", "世界概览"], ["merchants", "商家"], ["orders", "订单"], ["customers", "客户"], ["logistics", "物流与仓库"],
  ["tickets", "工单"], ["cases", "案例"], ["events", "世界事件"],
];

function useHash() {
  const [hash, setHash] = useState(location.hash);
  useEffect(() => {
    const change = () => setHash(location.hash);
    addEventListener("hashchange", change);
    return () => removeEventListener("hashchange", change);
  }, []);
  const [path, query = ""] = hash.replace(/^#\/?/, "").split("?");
  const [page = "", id = ""] = path.split("/");
  return { page, id, query: new URLSearchParams(query) };
}

async function post(url: string, body?: object) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await response.json();
  if (!response.ok) alert(data.detail ?? response.status);
  return data;
}

function Controls({ changed }: { changed: () => void }) {
  const [seed, setSeed] = useState(42);
  const [path, setPath] = useState("runs/world-42/world.json");
  const [playing, setPlaying] = useState(false);
  const [busy, setBusy] = useState(false);
  const run = async (url: string, body?: object) => {
    setBusy(true);
    try {
      return await post(url, body);
    } finally {
      setBusy(false);
      changed();
    }
  };
  useEffect(() => {
    if (!playing) return;
    let live = true;
    const tick = async () => {
      await post("/world/advance", { hours: 6 });
      changed();
      if (live) timer = window.setTimeout(tick, 1200);
    };
    let timer = window.setTimeout(tick, 0);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [playing]);
  return (
    <div className="controls">
      <button onClick={() => setPlaying(!playing)}>{playing ? "⏸ 暂停" : "▶ 继续"}</button>
      <button disabled={busy} onClick={() => run("/world/advance", { events: 1 })}>下一事件</button>
      <button disabled={busy} onClick={() => run("/world/advance", { hours: 6 })}>+6 小时</button>
      <button disabled={busy} onClick={() => run("/world/advance", { days: 1 })}>+1 天</button>
      <button disabled={busy} onClick={() => run("/world/advance", { days: 7 })}>+7 天</button>
      <button disabled={busy} onClick={() => run("/world/save").then((d) => alert(`已保存 ${d.path}`))}>保存</button>
      <span>
        <input value={path} onChange={(e) => setPath(e.target.value)} size={28} />
        <button disabled={busy} onClick={() => run("/world/load", { path })}>加载</button>
      </span>
      <span>
        <input type="number" value={seed} onChange={(e) => setSeed(Number(e.target.value))} />
        <button disabled={busy} onClick={() => confirm("丢弃当前未保存的世界？") && run("/world/new", { seed })}>
          新建世界
        </button>
      </span>
    </div>
  );
}

function Daily({ rows }: { rows: Row[] }) {
  const series: [string, string][] = [["orders", "订单"], ["delivered", "签收"], ["new_aftersales", "新售后"],
    ["open_aftersales", "未结售后"], ["available_units", "可售库存"]];
  if (!rows.length) return <p className="muted">推进时间后显示按天经营变化</p>;
  return (
    <div className="charts">
      {series.map(([key, label]) => {
        const max = Math.max(1, ...rows.map((r) => r[key]));
        return (
          <figure key={key}>
            <figcaption>{label}：最近一天 {rows[rows.length - 1][key]}</figcaption>
            <div className="bars">
              {rows.map((r) => (
                <i key={r.day} title={`第 ${r.day} 天：${r[key]}`} style={{ height: `${(r[key] / max) * 100}%` }} />
              ))}
            </div>
          </figure>
        );
      })}
    </div>
  );
}

function Overview({ v }: { v: number }) {
  const d = useApi("/world/summary", v);
  if (!d?.counts) return <p>{d?.error ?? "加载中"}</p>;
  return (
    <>
      <p>虚拟时间 <b>{d.time}</b>　种子 {d.seed}　运行目录 {d.run_dir}</p>
      <div className="stats">
        {Object.entries(d.counts).map(([k, n]) => <div key={k}><b>{String(n)}</b>{k}</div>)}
        <div><b>{d.inbound}</b>在途采购件数</div>
      </div>
      <Section title="按天经营变化"><Daily rows={d.daily} /></Section>
      <div className="grid">
        {([["订单进度", d.orders], ["履约", d.fulfillments], ["仓库与在途实物", d.inventory], ["退款", d.refunds],
          ["售后（问题/状态）", d.aftersales], ["工单（状态/负责人）", d.tickets], ["工作队列", d.queues]] as [string, Row][])
          .map(([title, data]) => (
            <Section key={title} title={title}>
              {Object.keys(data).length
                ? <table><tbody>{Object.entries(data).map(([k, n]) => <tr key={k}><td>{k}</td><td>{String(n)}</td></tr>)}</tbody></table>
                : <p className="muted">暂无数据</p>}
            </Section>
          ))}
      </div>
      <Section title="最近发生的事实"><Table rows={d.recent} /></Section>
    </>
  );
}

function Paged({ url, v }: { url: string; v: number }) {
  const [offset, setOffset] = useState(0);
  useEffect(() => setOffset(0), [url]);
  const d = useApi(`${url}${url.includes("?") ? "&" : "?"}offset=${offset}&limit=100`, v);
  if (!d?.rows) return <p>{d?.error ?? "加载中"}</p>;
  return (
    <>
      <p className="pager">
        共 {d.total} 条
        <button disabled={!offset} onClick={() => setOffset(offset - 100)}>上一页</button>
        <button disabled={offset + 100 >= d.total} onClick={() => setOffset(offset + 100)}>下一页</button>
      </p>
      <Table rows={d.rows} />
    </>
  );
}

function Events({ v, initial }: { v: number; initial: string }) {
  const [ref, setRef] = useState(initial);
  const [kind, setKind] = useState("");
  const [day, setDay] = useState("");
  useEffect(() => setRef(initial), [initial]);
  const query = new URLSearchParams({ ref, kind, ...(day ? { day } : {}) });
  return (
    <>
      <p className="pager">
        <input placeholder="对象编号（订单/客户/商家/请求/事件）" size={36} value={ref} onChange={(e) => setRef(e.target.value)} />
        <input placeholder="类型前缀，如 refund." value={kind} onChange={(e) => setKind(e.target.value)} />
        <input placeholder="第几天" type="number" value={day} onChange={(e) => setDay(e.target.value)} />
      </p>
      <Paged url={`/events?${query}`} v={v} />
    </>
  );
}

/** Detail pages: every top-level block of the response becomes a section. */
const TITLES: Record<string, string> = {
  merchant: "商家", listings: "商品与库存", purchase_orders: "采购", refunds: "退款", disputes: "争议", money: "资金流水",
  orders: "订单", order: "订单", payments: "付款", fulfillments: "履约", parcels: "包裹", aftersales: "售后诉求",
  requests: "业务请求", events: "相关事实", customer: "客户", messages: "沟通记录", parcel: "包裹", tracking: "跟踪记录",
  units: "包裹内实物", ticket: "工单", notes: "备注", timeline: "从业务发生到处理的时间线", event: "事实",
  cause_chain: "因果链", effects: "直接后果", queues: "节点队列与处理能力",
};

function Detail({ url, v }: { url: string; v: number }) {
  const d = useApi(url, v);
  if (!d || d.error) return <p>{d?.error ?? "加载中"}</p>;
  return (
    <>
      {Object.entries(d).map(([key, value]) => (
        <Section key={key} title={TITLES[key] ?? key}>
          {Array.isArray(value) ? <Table rows={value as Row[]} /> : <Fields data={value as Row} />}
        </Section>
      ))}
    </>
  );
}

function Cases({ v }: { v: number }) {
  const rows = useApi<Row[]>("/cases", v);
  if (!Array.isArray(rows)) return <p>加载中</p>;
  return (
    <>
      <p>
        案例在业务问题第一次到达客服时记录；带存档的可以直接用 <code>run-case</code> 接管，或填入上方“加载”框查看当时的世界。
        网页里产生的存档在点击“保存”后可用。
      </p>
      <Table rows={rows} hide={["time_text"]} />
    </>
  );
}

export default function App() {
  const { page, id, query } = useHash();
  const [v, setVersion] = useState(0);
  const changed = () => setVersion((x) => x + 1);
  const clock = useApi("/world/summary", v);
  return (
    <>
      <header>
        <strong>World Explorer</strong>
        <span className="clock"><Value name="time" value={clock?.time} /></span>
        <Controls changed={changed} />
        <nav>
          {NAV.map(([key, label]) => (
            <a key={key} href={`#/${key}`} className={page === key ? "on" : ""}>{label}</a>
          ))}
        </nav>
      </header>
      <main>
        {id ? <Detail url={`/${page}/${id}`} v={v} />
          : page === "" ? <Overview v={v} />
          : page === "merchants" ? <MerchantList v={v} />
          : page === "logistics" ? <><Detail url="/logistics" v={v} /><Section title="包裹"><Paged url="/parcels" v={v} /></Section></>
          : page === "events" ? <Events v={v} initial={query.get("ref") ?? ""} />
          : page === "cases" ? <Cases v={v} />
          : <Paged url={`/${page}`} v={v} />}
      </main>
    </>
  );
}

function MerchantList({ v }: { v: number }) {
  const rows = useApi<Row[]>("/merchants", v);
  return Array.isArray(rows) ? <Table rows={rows} /> : <p>加载中</p>;
}
