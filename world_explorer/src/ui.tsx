import { ReactNode, useEffect, useState } from "react";

export type Row = Record<string, any>;

export function useApi<T = any>(url: string, version: number): T | null {
  const [data, setData] = useState<{ url: string; value: T } | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let live = true;
    setError("");
    fetch(url)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`${r.status} ${url}`))))
      .then((value) => live && setData({ url, value }))
      .catch((e) => live && setError(String(e)));
    return () => {
      live = false;
    };
  }, [url, version]);
  if (error) return { error } as T;
  return data && data.url === url ? data.value : null;
}

const LABELS: Record<string, string> = {
  id: "编号", time: "时间", kind: "类型", status: "状态", merchant_id: "商家", customer_id: "客户", order_id: "订单",
  total: "金额", summary: "进度", aftersales: "售后", created_at: "创建", name: "名称", profile: "画像",
  region: "地区", balance: "余额", orders: "订单数", cash: "经营现金", pending: "待结算", available: "可用",
  held: "冻结", price: "价格", reserved: "预留", inbound: "在途", sku_id: "SKU", amount: "金额", reason: "原因",
  direction: "方向", actual_location: "实际位置", eta: "预计送达", carrier_id: "承运商", owner: "负责人",
  messages: "消息", updated_at: "更新", subject: "主题", sender: "发送方", text: "内容", place: "地点", at: "时间",
  issue: "问题", goal: "诉求", resolution: "结果", quantity: "数量", result: "结果", node: "节点",
  per_day: "日处理能力", waiting: "排队", done: "已完成", current: "正在处理", case_id: "案例",
  initial_issue: "初始问题", initial_goal: "初始诉求", now: "现在", snapshot: "存档", event_id: "事件",
  actor_type: "角色", actor_id: "执行者", object_refs: "相关对象", changes: "变化", cause_id: "原因事件",
  request_id: "请求", day: "天", order_ids: "订单", aftersale_ids: "售后", ticket_id: "工单", categories: "品类",
  skus: "在售型号", followup_ids: "跟进", opened_at: "提出", resolved_at: "结束", deadline: "期限",
};
const MONEY = /^(total|cash|pending|held|balance|price|amount|unit_price|unit_cost|refundable|monthly_income|refunded|order_value|compensated|pending_settlement)$/;

const ROUTES: [RegExp, string][] = [
  [/^M-\d+$/, "merchants"],
  [/^O-\d+$/, "orders"],
  [/^C-\d+$/, "customers"],
  [/^PA-\d+$/, "parcels"],
  [/^T-\d+$/, "tickets"],
  [/^E-\d+$/, "events"],
];

/** Any object id is a link; request and unit ids jump to the events that mention them. */
export function Value({ name, value }: { name: string; value: any }): ReactNode {
  if (value === null || value === undefined || value === "") return <span className="muted">—</span>;
  if (typeof value === "string") {
    const route = ROUTES.find(([pattern]) => pattern.test(value));
    if (route) return <a href={`#/${route[1]}/${value}`}>{value}</a>;
    if (/^(REQ|RF|PAY|PO|FF|AS|DP|U|SKU|SUP|WH|CR)-[\w-]+$/.test(value))
      return <a href={`#/events?ref=${value}`}>{value}</a>;
    return value;
  }
  if (typeof value === "number") return MONEY.test(name) ? `¥${(value / 100).toFixed(2)}` : String(value);
  if (typeof value === "boolean") return value ? "是" : "否";
  if (Array.isArray(value)) {
    if (!value.length) return <span className="muted">—</span>;
    if (typeof value[0] !== "object")
      return value.map((v, i) => (
        <span key={i}>
          {i > 0 && ", "}
          <Value name={name} value={v} />
        </span>
      ));
    return (
      <details>
        <summary>{value.length} 项</summary>
        <Table rows={value} />
      </details>
    );
  }
  return (
    <span className="pairs">
      {Object.entries(value).map(([k, v]) => (
        <span key={k}>
          <em>{LABELS[k] ?? k}</em> <Value name={k} value={v} />
        </span>
      ))}
    </span>
  );
}

export function Table({ rows, hide = [] }: { rows?: Row[]; hide?: string[] }) {
  if (!rows?.length) return <p className="muted">暂无数据</p>;
  const columns = [...new Set(rows.flatMap((r) => Object.keys(r)))].filter(
    (c) => !hide.includes(c) && rows.some((r) => r[c] !== null && r[c] !== undefined),
  );
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>{columns.map((c) => <th key={c}>{LABELS[c] ?? c}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i}>
              {columns.map((c) => (
                <td key={c}><Value name={c} value={row[c]} /></td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Fields({ data, hide = [] }: { data: Row; hide?: string[] }) {
  return (
    <dl>
      {Object.entries(data)
        .filter(([k, v]) => !hide.includes(k) && v !== null && v !== "" && !(Array.isArray(v) && !v.length))
        .map(([k, v]) => (
          <div key={k}>
            <dt>{LABELS[k] ?? k}</dt>
            <dd><Value name={k} value={v} /></dd>
          </div>
        ))}
    </dl>
  );
}

export function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <h2>{title}</h2>
      {children}
    </section>
  );
}
