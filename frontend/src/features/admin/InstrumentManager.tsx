import { useEffect, useState } from "react";

import { api } from "../../api/client";
import type { CatalogInstrument } from "../../api/types";

const INSTRUMENT_ID = /^[A-Z0-9]{1,20}-[A-Z0-9]{1,20}-SWAP$/;

interface InstrumentManagerProps {
  instruments: string[];
  maxInstruments: number;
  onChange: (instruments: string[]) => void;
}

function normalizeInstrument(value: string): string {
  return value.trim().toUpperCase();
}

export function InstrumentManager({
  instruments,
  maxInstruments,
  onChange,
}: InstrumentManagerProps) {
  const [query, setQuery] = useState("");
  const [editingInstrument, setEditingInstrument] = useState<string | null>(null);
  const [editedInstrument, setEditedInstrument] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [catalogQuery, setCatalogQuery] = useState("");
  const [catalogRows, setCatalogRows] = useState<CatalogInstrument[]>([]);
  const [catalogStatus, setCatalogStatus] = useState<"idle" | "loading" | "error">("idle");
  const filteredInstruments = instruments.filter((instrument) =>
    instrument.includes(normalizeInstrument(query)),
  );

  // Search OKX's tradable contracts so operators do not have to know an exact
  // id like SOL-USDT-SWAP — typing the coin name is enough.
  useEffect(() => {
    const text = catalogQuery.trim();
    if (!text) {
      setCatalogRows([]);
      setCatalogStatus("idle");
      return;
    }
    let cancelled = false;
    const controller = new AbortController();
    setCatalogStatus("loading");
    const timer = setTimeout(() => {
      api.catalog(text, controller.signal)
        .then((rows) => {
          if (cancelled) return;
          setCatalogRows(rows);
          setCatalogStatus("idle");
        })
        .catch((error) => {
          if (cancelled || (error as Error)?.name === "AbortError") return;
          setCatalogRows([]);
          setCatalogStatus("error");
        });
    }, 250);
    return () => {
      cancelled = true;
      clearTimeout(timer);
      controller.abort();
    };
  }, [catalogQuery]);

  const addFromCatalog = (instId: string) => {
    if (instruments.includes(instId)) {
      setError("该合约已在列表中。");
      return;
    }
    if (instruments.length >= maxInstruments) {
      setError(`最多 ${maxInstruments} 个合约，请先删除一个。`);
      return;
    }
    onChange([...instruments, instId]);
    setError(null);
  };

  const startEditing = (instrument: string) => {
    setEditingInstrument(instrument);
    setEditedInstrument(instrument);
    setError(null);
  };

  const saveEdit = (previousInstrument: string) => {
    const nextInstrument = normalizeInstrument(editedInstrument);
    if (!INSTRUMENT_ID.test(nextInstrument)) {
      setError("合约格式无效，请使用 XXX-USDT-SWAP 格式。");
      return;
    }
    if (nextInstrument !== previousInstrument && instruments.includes(nextInstrument)) {
      setError("该合约已在列表中。");
      return;
    }
    onChange(instruments.map((instrument) =>
      instrument === previousInstrument ? nextInstrument : instrument,
    ));
    setEditingInstrument(null);
    setError(null);
  };

  const removeInstrument = (instrument: string) => {
    if (instruments.length <= 1) return;
    onChange(instruments.filter((item) => item !== instrument));
    setError(null);
  };

  return (
    <div className="instrument-manager">
      <div className="instrument-manager-toolbar">
        <div className="field instrument-filter">
          <div className="instrument-filter-head">
            <label className="field-label" htmlFor="instrument-filter">筛选已配置合约</label>
            <span className="panel-count">{instruments.length} / {maxInstruments} 个合约</span>
          </div>
          <input id="instrument-filter" className="admin-input" value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="在已配置的合约里筛选" aria-label="搜索已配置合约" />
        </div>
      </div>

      <div className="instrument-manager-list" role="list" aria-label="已配置合约">
        {filteredInstruments.map((instrument) => (
          <div className="instrument-manager-row" role="listitem" key={instrument}>
            {editingInstrument === instrument ? (
              <>
                <input className="admin-input instrument-edit-input" type="text"
                  value={editedInstrument} maxLength={45} aria-label={`编辑 ${instrument}`}
                  onChange={(event) => setEditedInstrument(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter") saveEdit(instrument);
                    if (event.key === "Escape") setEditingInstrument(null);
                  }} />
                <button type="button" className="btn btn-ghost"
                  onClick={() => saveEdit(instrument)}>应用</button>
                <button type="button" className="btn btn-ghost"
                  onClick={() => setEditingInstrument(null)}>取消</button>
              </>
            ) : (
              <>
                <span className="mono instrument-manager-name">{instrument}</span>
                <div className="instrument-manager-actions">
                  <button type="button" className="btn btn-ghost"
                    aria-label={`编辑 ${instrument}`} onClick={() => startEditing(instrument)}>
                    编辑
                  </button>
                  <button type="button" className="btn btn-ghost"
                    aria-label={`删除 ${instrument}`} disabled={instruments.length <= 1}
                    onClick={() => removeInstrument(instrument)}>
                    删除
                  </button>
                </div>
              </>
            )}
          </div>
        ))}
        {filteredInstruments.length === 0 ? (
          <p className="text-muted instrument-manager-empty">
            {instruments.length
              ? "没有匹配的已配置合约；要新增请在下方搜索 OKX 合约。"
              : "还没有合约，请在下方搜索 OKX 合约后添加。"}
          </p>
        ) : null}
      </div>

      {error ? <p className="instrument-manager-error" role="alert">{error}</p> : null}

      <div className="admin-add-instrument">
        <label className="sr-only" htmlFor="catalog-query">搜索 OKX 合约</label>
        <input id="catalog-query" className="admin-input" type="text" value={catalogQuery}
          onChange={(event) => setCatalogQuery(event.target.value)}
          placeholder="搜索 OKX 合约：输入币种，如 SOL" aria-label="搜索 OKX 合约"
          autoComplete="off" spellCheck={false} maxLength={45} />
      </div>

      {catalogQuery.trim() ? (
        <div className="instrument-catalog" role="list" aria-label="OKX 合约搜索结果">
          {catalogStatus === "loading" ? (
            <p className="text-muted instrument-catalog-note">正在搜索…</p>
          ) : null}
          {catalogStatus === "error" ? (
            <p className="text-muted instrument-catalog-note">
              合约列表加载失败（检查 OKX 连接/代理），也可直接输入完整合约 ID。
            </p>
          ) : null}
          {catalogStatus === "idle" && catalogRows.length === 0 ? (
            <p className="text-muted instrument-catalog-note">没有匹配的 OKX 合约。</p>
          ) : null}
          {catalogRows.map((row) => {
            const added = instruments.includes(row.inst_id);
            return (
              <div className="instrument-catalog-row" key={row.inst_id}>
                <span className="mono">{row.inst_id}</span>
                <button type="button" className="btn btn-ghost"
                  aria-label={added ? `${row.inst_id} 已添加` : `添加 ${row.inst_id}`}
                  disabled={added || instruments.length >= maxInstruments}
                  onClick={() => addFromCatalog(row.inst_id)}>
                  {added ? "已添加" : "添加"}
                </button>
              </div>
            );
          })}
        </div>
      ) : null}



      <p className="admin-hint instrument-manager-hint">
        添加、编辑和删除会先更新本页待保存设置，点击页面底部“保存并生效”后应用到采集器。
      </p>
    </div>
  );
}
