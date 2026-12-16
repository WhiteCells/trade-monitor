import { useState } from "react";

import type { SettingsPayload } from "../../api/types";
import {
  useAdminSettings,
  useSaveAdminSettings,
} from "../../api/queries";
import { CollectorStatusBar } from "../../components/CollectorStatusBar";
import { ErrorState } from "../../components/ErrorState";
import { PageHeader } from "../../components/PageHeader";
import { NumberInput } from "../../components/NumberInput";
import { Panel } from "../../components/Panel";
import { RelativeTime } from "../../components/RelativeTime";
import { SchedulePreview } from "./SchedulePreview";
import { InstrumentManager } from "./InstrumentManager";
import { draftFrom, sameDraft, toggled, type Draft } from "./draft";
import { usePageTitle } from "../../hooks/usePageTitle";
import { cx } from "../../lib/cx";

const INSTRUMENT_ID = /^[A-Z0-9]{1,20}-[A-Z0-9]{1,20}-SWAP$/;

function optionalNumber(value: string): number | null {
  return value.trim() ? Number(value) : null;
}

function settingsPayload(draft: Draft): SettingsPayload {
  const accountEquity = draft.accountEquity.trim()
    ? Number(draft.accountEquity)
    : draft.clearAccountEquity ? null : undefined;
  return {
    market: {
      instruments: draft.instruments,
      bars: draft.bars,
      candle_limit: draft.candleLimit,
    },
    data: {
      interval_seconds: draft.interval,
    },
    trade: {
      td_mode: draft.tdMode,
      side: draft.side,
      ord_type: draft.orderType,
      size: draft.size,
      cost: optionalNumber(draft.cost),
      price: optionalNumber(draft.price),
      leverage: draft.leverage.trim() || null,
      trigger_price: optionalNumber(draft.triggerPrice),
      stop_loss_price: optionalNumber(draft.stopLossPrice),
      take_profit_price: optionalNumber(draft.takeProfitPrice),
      taker_fee_rate: draft.takerFeeRate,
      slippage_rate: draft.slippageRate,
      reduce_only: draft.reduceOnly,
      pos_side: draft.posSide || null,
    },
    strategy: {
      version: draft.strategyVersion,
      account_equity: accountEquity,
      contract_value: optionalNumber(draft.contractValue),
      lot_size: draft.lotSize,
      risk_per_trade: draft.riskPerTrade,
    },
  };
}

function validDraft(draft: Draft): boolean {
  const numericValues = [
    draft.interval, draft.candleLimit,
    draft.lotSize, draft.riskPerTrade, draft.takerFeeRate, draft.slippageRate,
  ];
  const optionalValues = [
    draft.cost, draft.price, draft.triggerPrice, draft.stopLossPrice,
    draft.takeProfitPrice, draft.accountEquity, draft.contractValue,
  ];
  return draft.instruments.length > 0
    && draft.instruments.every((item) => INSTRUMENT_ID.test(item))
    && draft.instruments.length <= 60
    && numericValues.every(Number.isFinite)
    && optionalValues.every((item) => item.trim() === "" || Number.isFinite(Number(item)))
    && /^(?=.*[1-9])\d+(?:\.\d{1,18})?$/.test(draft.size)
    && draft.interval >= 1 && draft.interval <= 300
    && Number.isInteger(draft.interval)
    && draft.candleLimit >= 1 && draft.candleLimit <= 300
    && draft.riskPerTrade > 0 && draft.riskPerTrade <= 1
    && draft.lotSize > 0
    && draft.takerFeeRate >= 0 && draft.slippageRate >= 0
    && draft.takerFeeRate + draft.slippageRate < 1
    && Number(draft.cost || 1) > 0
    && Number(draft.price || 1) > 0
    && Number(draft.triggerPrice || 1) > 0
    && Number(draft.stopLossPrice || 1) > 0
    && Number(draft.takeProfitPrice || 1) > 0
    && Number(draft.accountEquity || 1) > 0
    && Number(draft.contractValue || 1) > 0
    && (!draft.leverage || (/^\d{1,3}$/.test(draft.leverage)
      && Number(draft.leverage) >= 1 && Number(draft.leverage) <= 125));
}

export function AdminPage() {
  usePageTitle("后台设置");
  const settings = useAdminSettings();
  const save = useSaveAdminSettings();

  const [token, setToken] = useState("");
  const [override, setOverride] = useState<Draft | null>(null);
  const [message, setMessage] = useState<{ tone: "ok" | "error"; text: string } | null>(null);

  const draft = override ?? draftFrom(settings.data);
  const limits = settings.data?.limits;
  const ready = Boolean(settings.data) && draft.instruments.length > 0;
  const barOptions = limits?.bars ?? [];
  const dirty = settings.data
    ? !sameDraft(draft, draftFrom(settings.data))
    : false;
  const canSave = settings.data?.write_enabled && dirty && !save.isPending && validDraft(draft);

  const updateDraft = (patch: Partial<Draft>) => {
    setOverride((current) => ({ ...(current ?? draft), ...patch }));
    setMessage(null);
  };

  const handleSave = () => {
    if (!settings.data || !ready || !validDraft(draft)) return;
    save.mutate(
      { payload: settingsPayload(draft), token },
      {
        onSuccess: (data) => {
          setOverride(null);
          setToken("");
          setMessage({
            tone: "ok",
            text: `设置已保存。${data.applied?.instruments.length ?? draft.instruments.length} 个标的、${
              data.applied?.bars.length ?? draft.bars.length
            } 个周期已应用，每 ${data.applied?.interval_seconds ?? draft.interval} 秒采集一次。`,
          });
        },
        onError: (error) => {
          const detail = error instanceof Error ? error.message : String(error);
          setMessage({ tone: "error", text: detail });
        },
      },
    );
  };

  const resetDraft = () => {
    setOverride(null);
    setMessage(null);
  };

  return (
    <div className="page page-admin">
      <PageHeader
        eyebrow="OPERATIONS"
        title="后台设置"
        description={
          settings.data ? (
            <>
              调整行情采集参数。保存后立即热更新，最近调整于{" "}
              <RelativeTime value={settings.data.collector.last_reload_at} fallback="尚未修改" />
            </>
          ) : "调整行情采集、策略与交易预设。"
        }
      />

      {settings.isError && !settings.data ? (
        <ErrorState title="设置加载失败" error={settings.error}
          onRetry={() => void settings.refetch()} retryLabel="重新加载" />
      ) : null}

      {settings.data && ready ? (
        <>
          <CollectorStatusBar collector={settings.data.collector} />

          {!settings.data.write_enabled ? (
            <div className="inline-alert is-warn" role="alert">服务端未开启设置保存权限，当前只能查看。</div>
          ) : null}
          {message ? (
            <div className={cx("inline-alert", message.tone === "error" && "is-danger")} role="status">
              {message.text}
            </div>
          ) : null}

          <Panel title="市场与数据采集" description="选择需要采集的永续合约、周期，以及从 OKX 拉取数据的间隔。">
            <InstrumentManager
              instruments={draft.instruments}
              maxInstruments={limits?.max_instruments ?? 60}
              onChange={(instruments) => updateDraft({ instruments })}
            />

            <div className="admin-settings-grid">
              <label className="admin-field">
                <span className="field-label">K 线数量（根）</span>
                <NumberInput className="admin-input" integer min={1} max={300}
                  value={draft.candleLimit}
                  onChange={(value) => updateDraft({ candleLimit: value ?? 0 })} />
              </label>
            </div>

            <div className="admin-field">
              <span className="field-label">采集周期</span>
              <div className="admin-checklist admin-bars">
                {barOptions.map((option) => (
                  <label key={option.value}
                    className={cx("checkbox-field admin-check", option.derived && "is-derived")}
                    title={option.note ?? undefined}>
                    <input type="checkbox" checked={draft.bars.includes(option.value)}
                      onChange={() => updateDraft({ bars: toggled(draft.bars, option.value) })} />
                    <span className="mono">{option.value}</span>
                    {option.derived ? <span className="chip">聚合</span> : null}
                  </label>
                ))}
              </div>
            </div>

            <div className="admin-field">
              <label htmlFor="admin-interval" className="field-label">
                采集间隔（从 OKX 拉取，秒）：{draft.interval} 秒
              </label>
              <input id="admin-interval" className="admin-range" type="range"
                min={limits?.min_interval_seconds ?? 1}
                max={limits?.max_interval_seconds ?? 300} step={1} value={draft.interval}
                onChange={(event) => updateDraft({ interval: Number(event.target.value) })} />
              <div className="admin-presets">
                {[1, 3, 5, 10, 30, 60, 120, 300].map((value) => (
                  <button key={value} type="button"
                    className={cx("chip", draft.interval === value && "is-active")}
                    onClick={() => updateDraft({ interval: value })}>{value}s</button>
                ))}
                <NumberInput className="admin-interval-input" integer
                  min={limits?.min_interval_seconds ?? 1}
                  max={limits?.max_interval_seconds ?? 300}
                  value={draft.interval}
                  ariaLabel="采集间隔秒数"
                  onChange={(value) => updateDraft({ interval: value ?? 0 })} />
              </div>
              <p className="admin-hint">
                这是从 OKX 拉取行情的间隔：K 线、盘口与成交都按这个节拍请求。首页固定 1 秒刷新，K 线页跟随此间隔（最短 1 秒，最长 300 秒）。周期本身较长时，实际更新受 K 线周期限制。
              </p>
              <SchedulePreview interval={draft.interval} bars={draft.bars} />
            </div>
          </Panel>

          <Panel title="保存设置" description="采集参数立即热更新。">
            <div className="admin-save">
              <label className="admin-field admin-token">
                <span className="field-label">管理口令</span>
                <input className="admin-input" type="password" value={token}
                  onChange={(event) => setToken(event.target.value)}
                  placeholder="输入管理口令" autoComplete="new-password" />
              </label>
              <div className="admin-actions">
                <button type="button" className="btn btn-ghost" onClick={resetDraft} disabled={!dirty}>还原</button>
                <button type="button" className="btn btn-primary" onClick={handleSave}
                  disabled={!canSave}>
                  {save.isPending ? "保存中…" : dirty ? "保存并生效" : "没有改动"}
                </button>
              </div>
            </div>
            <p className="admin-hint">管理口令只保留在当前页面内存中，保存成功后清除。输入内容会按字段类型校验。</p>
          </Panel>

        </>
      ) : null}
    </div>
  );
}
