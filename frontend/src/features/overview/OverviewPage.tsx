import { useMarketOverview } from "../../api/queries";
import { ErrorState } from "../../components/ErrorState";
import { MetricCard } from "../../components/MetricCard";
import { PageHeader } from "../../components/PageHeader";
import { Panel } from "../../components/Panel";
import { RelativeTime } from "../../components/RelativeTime";
import { Skeleton, TableSkeleton } from "../../components/Skeleton";
import { usePageTitle } from "../../hooks/usePageTitle";
import { formatInteger } from "../../lib/format";
import { MarketTable } from "./MarketTable";

function OverviewSkeleton() {
  return (
    <>
      <div className="metrics-grid" aria-hidden="true">
        {Array.from({ length: 2 }, (_, index) => (
          <div className="metric-card" key={index}>
            <Skeleton width="45%" height="0.75rem" />
            <Skeleton width="60%" height="1.8rem" />
            <Skeleton width="70%" height="0.7rem" />
          </div>
        ))}
      </div>
      <section className="panel" aria-label="正在加载市场行情">
        <div className="panel-header" aria-hidden="true">
          <div className="panel-heading">
            <Skeleton width="110px" height="0.95rem" />
            <Skeleton width="260px" height="0.75rem" />
          </div>
          <Skeleton width="64px" height="0.7rem" />
        </div>
        <TableSkeleton rows={7} columns={8} label="正在加载市场行情" />
      </section>
    </>
  );
}

export function OverviewPage() {
  usePageTitle("行情总览");
  const { data, error, isPending, isError, refetch } =
    useMarketOverview();

  const refresh = () => {
    void refetch();
  };

  return (
    <div className="page page-overview">
      <PageHeader
        eyebrow="MARKET OVERVIEW"
        title="行情总览"
        description={
          data ? (
            <>
              数据生成于 <RelativeTime value={data.generated_at} /> · 每 1 秒自动刷新
            </>
          ) : (
            "实时行情与指标，每 1 秒自动刷新。"
          )
        }
      />

      {isPending ? <OverviewSkeleton /> : null}

      {isError && !data ? (
        <ErrorState
          title="行情数据加载失败"
          error={error}
          onRetry={refresh}
          retryLabel="重新加载"
        />
      ) : null}

      {data ? (
        <>
          {isError ? (
            <div className="inline-alert is-warn" role="alert">
              自动刷新失败，当前展示上一次成功获取的数据。
            </div>
          ) : null}

          <div className="metrics-grid">
            <MetricCard
              label="标的数"
              value={formatInteger(data.summary.total)}
              hint={`采集器覆盖 ${formatInteger(data.collector.instruments)} 个合约`}
              tone="accent"
            />
            <MetricCard
              label="数据延迟"
              value={formatInteger(data.summary.stale)}
              hint={data.summary.stale > 0 ? "个标的超过新鲜度阈值" : "全部标的数据新鲜"}
              tone={data.summary.stale > 0 ? "warn" : "default"}
            />
          </div>

          <Panel
            title="市场快照"
            description="点击任意行查看 K 线、多周期指标与行情摘要。"
            actions={
              <span className="panel-count">
                {formatInteger(data.instruments.length)} 个标的
              </span>
            }
            flush
          >
            <MarketTable rows={data.instruments} />
          </Panel>
        </>
      ) : null}
    </div>
  );
}
