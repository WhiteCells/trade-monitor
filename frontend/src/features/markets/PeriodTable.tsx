import { useMemo } from "react";

import type { FeatureRow } from "../../api/types";
import { EmptyState } from "../../components/EmptyState";
import { TableScroll } from "../../components/TableScroll";
import { FEATURE_BARS, barLabel } from "../../lib/constants";
import { cx } from "../../lib/cx";
import {
  formatPercent,
  formatPrice,
  formatRatio,
} from "../../lib/format";

interface PeriodTableProps {
  rows: FeatureRow[];
  activeBar?: string;
}

interface DisplayRow {
  bar: string;
  row: FeatureRow | null;
}

const KNOWN_BARS = new Set<string>(FEATURE_BARS);

export function PeriodTable({ rows, activeBar }: PeriodTableProps) {
  const displayRows = useMemo<DisplayRow[]>(() => {
    const byBar = new Map(rows.map((row) => [row.bar, row]));
    const ordered: DisplayRow[] = FEATURE_BARS.map((bar) => ({
      bar,
      row: byBar.get(bar) ?? null,
    }));
    const extras = rows
      .filter((row) => !KNOWN_BARS.has(row.bar))
      .map((row) => ({ bar: row.bar, row }));
    return [...ordered, ...extras];
  }, [rows]);

  if (rows.length === 0) {
    return (
      <EmptyState
        title="暂无多周期指标"
        description="特征快照尚未生成，等待采集器完成一轮计算后再试。"
        compact
      />
    );
  }

  return (
    <TableScroll label="多周期指标表">
      <table className="data-table feature-table">
        <caption className="sr-only">
          9 个周期的价格、RSI、MACD、成交量、支撑阻力和资金费率指标
        </caption>
        <thead>
          <tr>
            <th scope="col">周期</th>
            <th scope="col" className="num">
              价格
            </th>
            <th scope="col" className="num">
              RSI
            </th>
            <th scope="col" className="num">
              MACD 柱
            </th>
            <th scope="col" className="num">
              量比
            </th>
            <th scope="col" className="num">
              最近支撑
            </th>
            <th scope="col" className="num">
              距支撑
            </th>
            <th scope="col" className="num">
              最近阻力
            </th>
            <th scope="col" className="num">
              周期高 / 低
            </th>
            <th scope="col" className="num">
              资金费率
            </th>
            <th scope="col" className="num">
              多空比
            </th>
          </tr>
        </thead>
        <tbody>
          {displayRows.map(({ bar, row }) => {
            const fundingRate = row?.funding_rate;
            const funding =
              fundingRate !== null && fundingRate !== undefined
                ? formatPercent(fundingRate * 100, { digits: 4 })
                : "—";
            const histogram = row?.macd?.histogram;
            const volumeRatio = row?.volume?.ratio;
            return (
              <tr
                key={bar}
                className={cx(
                  !row && "row-muted",
                  activeBar === bar && "row-active-bar",
                )}
              >
                <th scope="row" className="bar-cell">
                  <span>{bar}</span>
                  <span className="bar-sub">{barLabel(bar)}</span>
                  {activeBar === bar ? (
                    <span className="bar-current">图中</span>
                  ) : null}
                </th>
                <td className="num">{formatPrice(row?.price)}</td>
                <td className="num">{formatRatio(row?.rsi, 1)}</td>
                <td
                  className={cx(
                    "num",
                    histogram !== null &&
                      histogram !== undefined &&
                      (histogram > 0 ? "text-long" : "text-short"),
                  )}
                >
                  {formatRatio(histogram, 4)}
                </td>
                <td className="num">
                  {volumeRatio !== null && volumeRatio !== undefined
                    ? `${formatRatio(volumeRatio, 2)}×`
                    : "—"}
                </td>
                <td className="num">
                  {formatPrice(row?.levels?.nearest_support)}
                </td>
                <td className="num">
                  {formatPercent(row?.levels?.distance_to_support_pct)}
                </td>
                <td className="num">
                  {formatPrice(row?.levels?.nearest_resistance)}
                </td>
                <td className="num combined-cell">
                  <span>{formatPrice(row?.period_high)}</span>
                  <span className="text-muted">{formatPrice(row?.period_low)}</span>
                </td>
                <td className="num">{funding}</td>
                <td className="num">{formatRatio(row?.long_short_ratio, 2)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <div className="table-footnote">
        <span>特征数据由后端定时计算，缺失周期以 “—” 显示。</span>
        <span className="table-footnote-right">
          RSI &gt; 70 超买 / &lt; 30 超卖
        </span>
      </div>
    </TableScroll>
  );
}
