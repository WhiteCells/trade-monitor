import { Link, useNavigate } from "react-router-dom";

import type { InstrumentSummary } from "../../api/types";
import { ChangeBadge } from "../../components/ChangeBadge";
import { EmptyState } from "../../components/EmptyState";
import { StatusDot } from "../../components/StatusDot";
import { TableScroll } from "../../components/TableScroll";
import { cx } from "../../lib/cx";
import {
  formatDateTime,
  formatFreshness,
  formatPercent,
  formatPrice,
  formatRatio,
} from "../../lib/format";

interface MarketTableProps {
  rows: InstrumentSummary[];
  caption?: string;
  emptyTitle?: string;
  emptyDescription?: string;
}

function rsiTone(value: number | null): string | undefined {
  if (value === null) return undefined;
  if (value >= 70) return "is-short";
  if (value <= 30) return "is-long";
  return undefined;
}

export function MarketTable({
  rows,
  caption = "市场行情快照",
  emptyTitle = "暂无行情数据",
  emptyDescription = "采集器尚未写入数据，请稍后刷新或前往数据健康页面检查。",
}: MarketTableProps) {
  const navigate = useNavigate();

  if (rows.length === 0) {
    return (
      <EmptyState title={emptyTitle} description={emptyDescription} compact />
    );
  }

  return (
    <TableScroll label="市场行情表">
      <table className="data-table market-table">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>
            <th scope="col">标的</th>
            <th scope="col" className="num">
              价格
            </th>
            <th scope="col" className="num">
              24h 涨跌
            </th>
            <th scope="col" className="num" title="按北京时间 00:00 起算，较昨收">
              日线涨跌
            </th>
            <th scope="col" className="num">
              RSI
            </th>
            <th scope="col" className="num">
              ATR%
            </th>
            <th scope="col" className="num" title="每 8 小时结算">
              资金费率
            </th>
            <th scope="col">新鲜度</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const detailPath = `/markets/${encodeURIComponent(row.inst_id)}`;
            return (
              <tr
                key={row.inst_id}
                className="clickable-row"
                onClick={() => navigate(detailPath)}
              >
                <td className="cell-instrument">
                  <Link
                    to={detailPath}
                    className="instrument-link"
                    onClick={(event) => event.stopPropagation()}
                  >
                    {row.inst_id}
                  </Link>
                  <span className="instrument-meta">
                    {row.stale ? "数据过期" : "实时快照"}
                  </span>
                </td>
                <td className="num price-cell">{formatPrice(row.price)}</td>
                <td className="num">
                  <ChangeBadge value={row.change_24h_pct} label="24 小时涨跌" />
                </td>
                <td className="num">
                  <ChangeBadge value={row.change_1d_pct} label="日线涨跌" />
                </td>
                <td className={cx("num", rsiTone(row.rsi))}>
                  {formatRatio(row.rsi, 1)}
                </td>
                <td className="num">{formatPercent(row.atr_pct)}</td>
                <td className="num" title="每 8 小时结算">
                  {row.funding_rate === null ? "—" : formatPercent(row.funding_rate * 100, { digits: 4 })}
                </td>
                <td>
                  <span
                    className={cx("freshness", row.stale && "is-stale")}
                    title={formatDateTime(row.updated_at)}
                  >
                    <StatusDot tone={row.stale ? "warning" : "online"} />
                    {formatFreshness(row.freshness_seconds)}
                  </span>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </TableScroll>
  );
}
