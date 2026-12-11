import { Link, useParams, useSearchParams } from "react-router-dom";

import type { Candle } from "../../api/types";

import {
  useCandles,
  useInstrumentFeatures,
  useMarketOverview,
} from "../../api/queries";
import { ChangeBadge } from "../../components/ChangeBadge";
import { ErrorState } from "../../components/ErrorState";
import { ArrowLeftIcon } from "../../components/Icons";
import { PageHeader } from "../../components/PageHeader";
import { Panel } from "../../components/Panel";
import { RelativeTime } from "../../components/RelativeTime";
import { Skeleton, TableSkeleton } from "../../components/Skeleton";
import { usePageTitle } from "../../hooks/usePageTitle";
import {
  CANDLE_LIMIT,
  CHART_BARS,
  DEFAULT_CHART_BAR,
  barLabel,
  isChartBar,
  type ChartBar,
} from "../../lib/constants";
import { cx } from "../../lib/cx";
import {
  formatPercent,
  formatPrice,
  formatRatio,
  normalizeTimestamp,
} from "../../lib/format";
import { CandleChart } from "./CandleChart";
import { PeriodTable } from "./PeriodTable";

export function MarketDetailPage() {
  const params = useParams<{ instId: string }>();
  const instId = params.instId ?? "";
  const [searchParams, setSearchParams] = useSearchParams();
  const rawBar = searchParams.get("bar");
  const bar: ChartBar = isChartBar(rawBar) ? rawBar : DEFAULT_CHART_BAR;

  usePageTitle(instId ? `${instId} 行情` : "行情详情");

  const overview = useMarketOverview();
  const candles = useCandles(instId, bar, CANDLE_LIMIT, Boolean(instId));
  const features = useInstrumentFeatures(instId, Boolean(instId));

  const summary = overview.data?.instruments.find(
    (item) => item.inst_id === instId,
  );
  const lastCandle = (candles.data?.candles ?? []).reduce<Candle | null>(
    (latest, candle) =>
      latest === null ||
      normalizeTimestamp(candle.ts) > normalizeTimestamp(latest.ts)
        ? candle
        : latest,
    null,
  );
  const price = summary?.price ?? lastCandle?.close ?? null;

  const selectBar = (next: ChartBar) => {
    setSearchParams(
      (previous) => {
        const updated = new URLSearchParams(previous);
        updated.set("bar", next);
        return updated;
      },
      { replace: true },
    );
  };


  if (!instId) {
    return (
      <div className="page">
        <ErrorState
          title="缺少标的参数"
          message="请从行情列表或总览页选择一个标的。"
        />
      </div>
    );
  }

  return (
    <div className="page page-detail">
      <PageHeader
        eyebrow="MARKET DETAIL"
        title={instId}
        description={
          <>
            永续合约 · {barLabel(bar)} K 线 · 数据更新于{" "}
            <RelativeTime value={summary?.updated_at ?? lastCandle?.ts} />
          </>
        }
        actions={
          <>
            <Link className="btn btn-ghost" to="/markets">
              <ArrowLeftIcon className="icon" />
              <span>返回行情</span>
            </Link>
          </>
        }
      />

      <div className="detail-stats" aria-label="行情摘要">
        <div className="detail-stat detail-stat-price">
          <span>最新价</span>
          <strong>{formatPrice(price)}</strong>
          <ChangeBadge value={summary?.change_24h_pct} label="24 小时涨跌" />
        </div>
        <div className="detail-stat">
          <span>日线涨跌</span>
          <strong>
            <ChangeBadge value={summary?.change_1d_pct} label="日线涨跌" />
          </strong>
          <small>北京时间 00:00 起</small>
        </div>
        <div className="detail-stat">
          <span>RSI</span>
          <strong>{formatRatio(summary?.rsi, 1)}</strong>
          <small>最新特征</small>
        </div>
        <div className="detail-stat">
          <span>ATR%</span>
          <strong>{formatPercent(summary?.atr_pct)}</strong>
          <small>波动率</small>
        </div>
        <div className="detail-stat">
          <span>资金费率</span>
          <strong>
            {summary?.funding_rate == null
              ? "—"
              : formatPercent(summary.funding_rate * 100, { digits: 4 })}
          </strong>
          <small>每 8 小时</small>
        </div>
        <div className="detail-stat">
          <span>24h 区间</span>
          <strong className="detail-range">
            {formatPrice(summary?.low_24h)} – {formatPrice(summary?.high_24h)}
          </strong>
          <small>最低 / 最高</small>
        </div>
        <div className="detail-stat">
          <span>新鲜度</span>
          <strong className={summary?.stale ? "text-warn" : undefined}>
            {summary?.stale ? "数据过期" : "实时"}
          </strong>
          <small>
            <RelativeTime value={summary?.updated_at} fallback="等待采集" />
          </small>
        </div>
      </div>

      {summary?.stale ? (
        <div className="inline-alert" role="alert">
          该标的数据已超过新鲜度阈值，展示的价格与指标可能滞后。
        </div>
      ) : null}

      <div className="detail-grid">
        <div className="detail-main">
          <Panel
            title="K 线图"
            description={`${barLabel(bar)} · 最近 ${CANDLE_LIMIT} 根 · 点击右上方切换周期`}
            actions={
              <div className="bar-switch" role="group" aria-label="K 线周期">
                {CHART_BARS.map((item) => (
                  <button
                    key={item}
                    type="button"
                    className={cx("bar-button", bar === item && "is-active")}
                    aria-pressed={bar === item}
                    onClick={() => selectBar(item)}
                  >
                    {item}
                  </button>
                ))}
              </div>
            }
            className="chart-panel"
          >
            {candles.isPending ? (
              <div className="chart-loading" aria-label="正在加载 K 线">
                <Skeleton width="100%" height="26rem" />
              </div>
            ) : candles.isError && !candles.data ? (
              <ErrorState
                title="K 线加载失败"
                error={candles.error}
                onRetry={() => void candles.refetch()}
                compact
              />
            ) : (
              <CandleChart
                candles={candles.data?.candles ?? []}
                instId={instId}
                bar={bar}
              />
            )}
            {candles.isError && candles.data ? (
              <p className="inline-alert" role="alert">
                K 线刷新失败，当前展示上一次成功获取的数据。
              </p>
            ) : null}
          </Panel>
        </div>

      </div>

      <Panel
        title="多周期指标"
        description="覆盖 1m 至 1Y 共 9 个周期，当前图表周期高亮显示。"
        actions={
          features.data?.updated_at ? (
            <span className="panel-count">
              更新于 <RelativeTime value={features.data.updated_at} />
            </span>
          ) : null
        }
        flush
      >
        {features.isPending ? (
          <TableSkeleton rows={9} columns={9} label="正在加载多周期指标" />
        ) : features.isError && !features.data ? (
          <ErrorState
            title="多周期指标加载失败"
            error={features.error}
            onRetry={() => void features.refetch()}
            compact
          />
        ) : (
          <>
            {features.isError ? (
              <p className="inline-alert" role="alert">
                指标刷新失败，当前展示上一次成功获取的数据。
              </p>
            ) : null}
            <PeriodTable rows={features.data?.bars ?? []} activeBar={bar} />
          </>
        )}
      </Panel>

    </div>
  );
}
