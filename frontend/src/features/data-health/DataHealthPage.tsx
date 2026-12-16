import { useMemo, useState } from "react";

import { useDataHealth } from "../../api/queries";
import { EmptyState } from "../../components/EmptyState";
import { ErrorState } from "../../components/ErrorState";
import { AlertIcon } from "../../components/Icons";
import { MetricCard } from "../../components/MetricCard";
import { PageHeader } from "../../components/PageHeader";
import { Panel } from "../../components/Panel";
import { RelativeTime } from "../../components/RelativeTime";
import { Skeleton, TableSkeleton } from "../../components/Skeleton";
import { StatusDot } from "../../components/StatusDot";
import { TableScroll } from "../../components/TableScroll";
import { usePageTitle } from "../../hooks/usePageTitle";
import { cx } from "../../lib/cx";
import {
  formatDateTime,
  formatInteger,
  formatLag,
} from "../../lib/format";
import {
  isDataHealthAbnormal,
  lagSeverity,
  summarizeDataHealth,
} from "./health";

const SEVERITY_LABEL = {
  ok: "正常",
  warn: "延迟",
  danger: "异常",
} as const;

export function DataHealthPage() {
  usePageTitle("数据健康");
  const { data, error, isPending, isError, refetch } =
    useDataHealth();
  const [onlyAbnormal, setOnlyAbnormal] = useState(false);

  const items = useMemo(() => data?.instruments ?? [], [data]);
  const summary = useMemo(() => summarizeDataHealth(items), [items]);
  const filtered = useMemo(
    () => (onlyAbnormal ? items.filter(isDataHealthAbnormal) : items),
    [items, onlyAbnormal],
  );
  const healthy = Boolean(data?.ok) && summary.abnormal === 0;

  const refresh = () => {
    void refetch();
  };

  return (
    <div className="page page-data">
      <PageHeader
        eyebrow="DATA HEALTH"
        title="数据健康"
        description={
          data ? (
            <>
              数据生成于 <RelativeTime value={data.generated_at} /> · 每 30 秒自动巡检
            </>
          ) : (
            "按标的与周期检查 K 线行数、最后时间、延迟与缺口。"
          )
        }
      />

      {isPending ? (
        <>
          <div className="metrics-grid" aria-hidden="true">
            {Array.from({ length: 4 }, (_, index) => (
              <div className="metric-card" key={index}>
                <Skeleton width="40%" height="0.7rem" />
                <Skeleton width="55%" height="1.8rem" />
              </div>
            ))}
          </div>
          <section className="panel" aria-label="正在加载数据健康">
            <div className="panel-header" aria-hidden="true">
              <div className="panel-heading">
                <Skeleton width="120px" height="0.95rem" />
                <Skeleton width="300px" height="0.75rem" />
              </div>
              <Skeleton width="56px" height="0.7rem" />
            </div>
            <TableSkeleton rows={8} columns={7} label="正在巡检数据" />
          </section>
        </>
      ) : null}

      {isError && !data ? (
        <ErrorState
          title="数据健康加载失败"
          error={error}
          onRetry={refresh}
          retryLabel="重新巡检"
        />
      ) : null}

      {data ? (
        <>
          {isError ? (
            <div className="inline-alert is-warn" role="alert">
              巡检刷新失败，当前展示上一次成功获取的结果。
            </div>
          ) : null}

          <div className="metrics-grid">
            <MetricCard
              label="总体状态"
              value={healthy ? "正常" : "异常"}
              hint={`${formatInteger(summary.healthy)} / ${formatInteger(summary.total)} 个组合正常`}
              tone={healthy ? "long" : "warn"}
            />
            <MetricCard
              label="监控组合"
              value={formatInteger(summary.total)}
              hint="标的 × 周期"
            />
            <MetricCard
              label="异常项"
              value={formatInteger(summary.abnormal)}
              hint={summary.missing > 0 ? `${summary.missing} 项从未写入` : "延迟或缺口"}
              tone={summary.abnormal > 0 ? "warn" : "default"}
            />
            <MetricCard
              label="数据缺口"
              value={formatInteger(summary.gaps)}
              hint={`共 ${formatInteger(summary.rows)} 行 K 线`}
              tone={summary.gaps > 0 ? "warn" : "default"}
            />
          </div>

          <section
            className={cx("health-banner", healthy ? "is-ok" : "is-bad")}
            aria-label="数据管道总体状态"
          >
            <StatusDot tone={healthy ? "online" : "warning"} pulse={!healthy} />
            <div className="health-banner-copy">
              <strong>
                {healthy
                  ? "数据管道运行正常"
                  : "检测到数据延迟或缺口，请检查采集器"}
              </strong>
              <p>
                最差延迟{" "}
                {formatLag(summary.worstLag)}
              </p>
            </div>
          </section>

          {data.errors.length > 0 ? (
            <section className="error-list" aria-label="巡检错误">
              <h2>
                <AlertIcon /> 巡检错误
              </h2>
              <ul>
                {data.errors.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </section>
          ) : null}

          <Panel
            title="标的与周期明细"
            description="延迟按周期长度判断：超过 1.5 个周期标记延迟，超过 3 个周期标记异常。"
            actions={<span className="panel-count">{formatInteger(filtered.length)} 项</span>}
            flush
          >
            <div className="table-toolbar">
              <label className="checkbox-field" htmlFor="only-abnormal">
                <input
                  id="only-abnormal"
                  type="checkbox"
                  checked={onlyAbnormal}
                  onChange={(event) => setOnlyAbnormal(event.target.checked)}
                />
                <span>仅看异常项</span>
              </label>
            </div>

            {items.length === 0 ? (
              <EmptyState
                title="暂无巡检数据"
                description="数据目录为空，或采集器尚未开始写入。"
                compact
              />
            ) : filtered.length === 0 ? (
              <EmptyState
                title="全部组合健康"
                description="当前没有延迟、异常或缺口。"
                compact
              />
            ) : (
              <TableScroll label="数据健康明细表">
                <table className="data-table health-table">
                  <caption className="sr-only">
                    每个标的与周期的行数、最后时间、延迟、缺口和状态
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col">标的</th>
                      <th scope="col">周期</th>
                      <th scope="col" className="num">
                        行数
                      </th>
                      <th scope="col">最后时间</th>
                      <th scope="col" className="num">
                        延迟
                      </th>
                      <th scope="col" className="num">
                        缺口
                      </th>
                      <th scope="col">状态</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filtered.map((item) => {
                      const severity = lagSeverity(item);
                      return (
                        <tr
                          key={`${item.inst_id}-${item.bar}`}
                          className={cx(`row-${severity}`)}
                        >
                          <td className="cell-instrument">
                            <span className="instrument-name">{item.inst_id}</span>
                          </td>
                          <td>
                            <span className="bar-tag">{item.bar}</span>
                          </td>
                          <td className="num">{formatInteger(item.rows)}</td>
                          <td title={formatDateTime(item.last_ts)}>
                            <RelativeTime value={item.last_ts} fallback="从未写入" />
                          </td>
                          <td
                            className={cx(
                              "num",
                              severity === "danger" && "text-danger",
                              severity === "warn" && "text-warn",
                            )}
                          >
                            {formatLag(item.lag_seconds)}
                          </td>
                          <td className={cx("num", item.gaps > 0 && "text-danger")}>
                            {formatInteger(item.gaps)}
                          </td>
                          <td>
                            <span className={`badge health-badge health-${severity}`}>
                              {SEVERITY_LABEL[severity]}
                            </span>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </TableScroll>
            )}
          </Panel>
        </>
      ) : null}
    </div>
  );
}
