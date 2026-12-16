import { useEffect, useState } from "react";

import { useC2CQuotes } from "../../api/queries";
import type { C2CQuote } from "../../api/types";
import { EmptyState } from "../../components/EmptyState";
import { ErrorState } from "../../components/ErrorState";
import { PageHeader } from "../../components/PageHeader";
import { Panel } from "../../components/Panel";
import { Skeleton, TableSkeleton } from "../../components/Skeleton";
import { TableScroll } from "../../components/TableScroll";
import { usePageTitle } from "../../hooks/usePageTitle";

const PAYMENT_LABELS: Record<string, string> = {
  aliPay: "支付宝",
  wxPay: "微信",
  bank: "银行卡",
};

/** OKX 的支付方式代码转中文；未知代码原样展示。 */
export function paymentLabel(code: string): string {
  return PAYMENT_LABELS[code] ?? code;
}

function money(value: string, digits = 2): string {
  const number = Number(value);
  if (!Number.isFinite(number)) return value;
  return number.toLocaleString("zh-CN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

function C2CTable({ rows, emptyTitle }: { rows: C2CQuote[]; emptyTitle: string }) {
  if (rows.length === 0) {
    return <EmptyState title={emptyTitle} description="稍后会自动刷新，请留意价格与限额变化。" compact />;
  }
  return (
    <TableScroll label="C2C 报价">
      <table className="data-table c2c-table">
        <thead>
          <tr>
            <th scope="col" className="num">价格 (CNY)</th>
            <th scope="col" className="num">可用 (USDT)</th>
            <th scope="col" className="num">单笔限额 (CNY)</th>
            <th scope="col">支付方式</th>
            <th scope="col">商家</th>
            <th scope="col" className="num">成交</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.ad_id}>
              <td className="num c2c-price">{money(row.price, 2)}</td>
              <td className="num">{money(row.available_amount, 2)}</td>
              <td className="num">
                {money(row.min_amount, 0)} – {money(row.max_amount, 0)}
              </td>
              <td>
                <span className="chip-list">
                  {row.payment_methods.map((code) => (
                    <span className="chip" key={code}>{paymentLabel(code)}</span>
                  ))}
                </span>
              </td>
              <td className="c2c-merchant" title={row.merchant}>{row.merchant || "—"}</td>
              <td className="num">
                {row.completed_rate != null ? `${(Number(row.completed_rate) * 100).toFixed(1)}%` : "—"}
                {row.completed_orders != null ? ` · ${row.completed_orders} 单` : ""}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </TableScroll>
  );
}

/** 金额输入做 350ms 防抖，避免每敲一个数字都打一次接口。 */
function useDebounced(value: string, delay = 350): string {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), delay);
    return () => clearTimeout(timer);
  }, [value, delay]);
  return debounced;
}

export function C2CPage() {
  usePageTitle("C2C 报价");
  const [amount, setAmount] = useState("");
  const [payment, setPayment] = useState("all");
  const [limit, setLimit] = useState(10);
  const debouncedAmount = useDebounced(amount);
  const amountIsValid = debouncedAmount.trim() === "" || Number(debouncedAmount) > 0;
  const filters = {
    amount: amountIsValid && debouncedAmount.trim() ? debouncedAmount.trim() : undefined,
    payment,
    limit,
  };
  const { data, error, isPending, isError, refetch } = useC2CQuotes(filters);
  const buy = data?.quotes.buy ?? [];
  const sell = data?.quotes.sell ?? [];

  return (
    <div className="page page-c2c">
      <PageHeader eyebrow="C2C MARKET" title="C2C 报价" />

      <div className="c2c-filters">
        <label className="c2c-filter">
          <span className="field-label">金额（CNY）</span>
          <input className="admin-input" type="text" inputMode="decimal"
            placeholder="不限" value={amount}
            onChange={(event) => {
              const raw = event.target.value;
              // 只允许数字、小数点与负号，避免 type=number 的滚轮/科学计数问题
              if (/^-?\d*\.?\d*$/.test(raw)) setAmount(raw);
            }} />
        </label>
        <label className="c2c-filter">
          <span className="field-label">支付方式</span>
          <select className="select" value={payment}
            onChange={(event) => setPayment(event.target.value)}>
            <option value="all">全部</option>
            <option value="aliPay">支付宝</option>
            <option value="wxPay">微信</option>
            <option value="bank">银行卡</option>
          </select>
        </label>
        <label className="c2c-filter">
          <span className="field-label">条数</span>
          <select className="select" value={limit}
            onChange={(event) => setLimit(Number(event.target.value))}>
            {[5, 10, 20, 50].map((value) => (
              <option key={value} value={value}>{value} 条</option>
            ))}
          </select>
        </label>
      </div>
      {!amountIsValid ? (
        <p className="c2c-filter-hint" role="alert">金额需为正数；留空表示不限。</p>
      ) : null}

      {isPending ? (
        <div className="c2c-grid" aria-label="正在加载 C2C 报价">
          {[0, 1].map((index) => (
            <section className="panel" key={index}>
              <div className="panel-header" aria-hidden="true">
                <div className="panel-heading">
                  <Skeleton width="86px" height="0.95rem" />
                  <Skeleton width="220px" height="0.75rem" />
                </div>
              </div>
              <TableSkeleton rows={8} columns={6} label="正在加载 C2C 报价" />
            </section>
          ))}
        </div>
      ) : null}

      {isError && !data ? (
        <ErrorState title="C2C 报价加载失败" error={error}
          onRetry={() => void refetch()} retryLabel="重新获取" />
      ) : null}

      {data ? (
        <>
          {isError ? (
            <div className="inline-alert is-warn" role="alert">
              自动刷新失败，当前展示上一次成功获取的报价。
            </div>
          ) : null}
          <div className="c2c-grid">
            <Panel title="买入 USDT"
              description={`你支付 CNY，按价格从低到高 · ${data.matched_counts.buy ?? buy.length} 条`}
              flush>
              <C2CTable rows={buy} emptyTitle="暂无可买入的报价" />
            </Panel>
            <Panel title="卖出 USDT"
              description={`你收到 CNY，按价格从高到低 · ${data.matched_counts.sell ?? sell.length} 条`}
              flush>
              <C2CTable rows={sell} emptyTitle="暂无可卖出的报价" />
            </Panel>
          </div>
        </>
      ) : null}
    </div>
  );
}
