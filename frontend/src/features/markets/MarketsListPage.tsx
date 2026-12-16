import { useMemo, useState } from "react";

import { useMarketOverview } from "../../api/queries";
import { EmptyState } from "../../components/EmptyState";
import { ErrorState } from "../../components/ErrorState";
import { SearchIcon } from "../../components/Icons";
import { PageHeader } from "../../components/PageHeader";
import { Panel } from "../../components/Panel";
import { TableSkeleton } from "../../components/Skeleton";
import { usePageTitle } from "../../hooks/usePageTitle";
import { formatInteger } from "../../lib/format";
import { MarketTable } from "../overview/MarketTable";

export function MarketsListPage() {
  usePageTitle("行情列表");
  const { data, error, isPending, isError, refetch } =
    useMarketOverview();
  const [query, setQuery] = useState("");

  const filtered = useMemo(() => {
    const keyword = query.trim().toUpperCase();
    if (!keyword) return data?.instruments ?? [];
    return (data?.instruments ?? []).filter((row) =>
      row.inst_id.toUpperCase().includes(keyword),
    );
  }, [data, query]);

  const refresh = () => {
    void refetch();
  };

  return (
    <div className="page page-markets">
      <PageHeader
        eyebrow="MARKETS"
        title="行情列表"
        description="全部标的的实时快照，点击行进入 K 线与多周期指标详情。"
      />

      {isError && !data ? (
        <ErrorState
          title="行情列表加载失败"
          error={error}
          onRetry={refresh}
          retryLabel="重新加载"
        />
      ) : null}

      <Panel
        title="全部标的"
        description={`共 ${formatInteger(data?.instruments.length ?? 0)} 个合约，支持按标的名称筛选。`}
        actions={<span className="panel-count">{formatInteger(filtered.length)} 条</span>}
        flush
      >
        <div className="table-toolbar">
          <label className="field-label" htmlFor="market-search">
            筛选标的
          </label>
          <div className="search-field">
            <SearchIcon className="search-icon" />
            <input
              id="market-search"
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="例如 BTC、ETH"
              autoComplete="off"
            />
          </div>
        </div>

        {isPending ? (
          <TableSkeleton rows={8} columns={8} label="正在加载行情列表" />
        ) : filtered.length === 0 ? (
          query ? (
            <EmptyState
              title="没有匹配的标的"
              description={`未找到包含“${query.trim()}”的合约，试试其他关键词。`}
              compact
            />
          ) : (
            <EmptyState
              title="暂无行情数据"
              description="采集器尚未写入数据，请稍后刷新或检查数据健康。"
              compact
            />
          )
        ) : (
          <MarketTable rows={filtered} caption="全部标的行情快照" />
        )}
      </Panel>
    </div>
  );
}
