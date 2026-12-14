import { useEffect, useState, type DragEvent, type KeyboardEvent } from "react";

import { api } from "../../api/client";
import type { CatalogInstrument } from "../../api/types";
import { GripIcon } from "../../components/Icons";
import { cx } from "../../lib/cx";
import { moved } from "./draft";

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
  const [dragging, setDragging] = useState<string | null>(null);
  const [dropTarget, setDropTarget] = useState<{ instrument: string; after: boolean } | null>(null);
  const filteredInstruments = instruments.filter((instrument) =>
    instrument.includes(normalizeInstrument(query)),
  );

  // Search OKX's tradable contracts so operators do not have to know an exact
  // id like SOL-USDT-SWAP — typing the coin name is enough.
  useEffect(() => {
    const text = catalogQuery.trim();
    if (!text) return;
    let cancelled = false;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      setCatalogStatus("loading");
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

  // Keyboard fallback: move one visible neighbour with ↑ / ↓ on the handle.
  const moveInstrument = (instrument: string, direction: -1 | 1) => {
    const visibleIndex = filteredInstruments.indexOf(instrument);
    const neighbour = filteredInstruments[visibleIndex + direction];
    if (visibleIndex < 0 || !neighbour) return;
    onChange(moved(instruments, instruments.indexOf(instrument), instruments.indexOf(neighbour)));
    setError(null);
  };

  // Drop next to the visible row under the pointer. Positions are resolved in
  // the full list, so rows hidden by the filter keep their relative place.
  const reorderInstrument = (instrument: string, target: string, after: boolean) => {
    const from = instruments.indexOf(instrument);
    const targetIndex = instruments.indexOf(target);
    if (from < 0 || targetIndex < 0) return;
    let to = targetIndex + (after ? 1 : 0);
    if (from < to) to -= 1;
    if (from === to) return;
    onChange(moved(instruments, from, to));
    setError(null);
  };

  const endDrag = () => {
    setDragging(null);
    setDropTarget(null);
  };

  const handleDragStart = (event: DragEvent<HTMLDivElement>, instrument: string) => {
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", instrument);
    setDragging(instrument);
    setDropTarget(null);
    setError(null);
  };

  const handleDragOver = (event: DragEvent<HTMLDivElement>, instrument: string) => {
    if (!dragging || dragging === instrument) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "move";
    const rect = event.currentTarget.getBoundingClientRect();
    const after = event.clientY > rect.top + rect.height / 2;
    setDropTarget((current) =>
      current?.instrument === instrument && current.after === after
        ? current
        : { instrument, after },
    );
  };

  const handleDragLeave = (event: DragEvent<HTMLDivElement>, instrument: string) => {
    if (event.currentTarget.contains(event.relatedTarget as Node | null)) return;
    setDropTarget((current) => (current?.instrument === instrument ? null : current));
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>, target: string) => {
    event.preventDefault();
    if (!dragging || dragging === target) {
      endDrag();
      return;
    }
    const rect = event.currentTarget.getBoundingClientRect();
    reorderInstrument(dragging, target, event.clientY > rect.top + rect.height / 2);
    endDrag();
  };

  const handleHandleKeyDown = (event: KeyboardEvent<HTMLButtonElement>, instrument: string) => {
    if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return;
    event.preventDefault();
    moveInstrument(instrument, event.key === "ArrowUp" ? -1 : 1);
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
          <div
            className={cx(
              "instrument-manager-row",
              dragging === instrument && "is-dragging",
              dropTarget?.instrument === instrument && (dropTarget.after ? "is-drop-after" : "is-drop-before"),
            )}
            role="listitem"
            key={instrument}
            draggable={editingInstrument !== instrument}
            onDragStart={(event) => handleDragStart(event, instrument)}
            onDragOver={(event) => handleDragOver(event, instrument)}
            onDragLeave={(event) => handleDragLeave(event, instrument)}
            onDrop={(event) => handleDrop(event, instrument)}
            onDragEnd={endDrag}
          >
            {editingInstrument === instrument ? (
              <>
                <span className="instrument-drag-handle is-static" aria-hidden="true">
                  <GripIcon />
                </span>
                <span className="instrument-manager-index" aria-hidden="true">
                  {instruments.indexOf(instrument) + 1}
                </span>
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
                <button type="button" className="instrument-drag-handle"
                  aria-label={`拖动排序 ${instrument}`}
                  title="按住拖动排序；聚焦后用 ↑ ↓ 键移动"
                  onKeyDown={(event) => handleHandleKeyDown(event, instrument)}>
                  <GripIcon />
                </button>
                <span className="instrument-manager-index" aria-hidden="true">
                  {instruments.indexOf(instrument) + 1}
                </span>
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
          onChange={(event) => {
            const value = event.target.value;
            setCatalogQuery(value);
            // 清空搜索时同步清空结果，避免旧结果留在页面上。
            if (!value.trim()) {
              setCatalogRows([]);
              setCatalogStatus("idle");
            }
          }}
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
        按住左侧拖动手柄即可调整顺序（键盘聚焦后可用 ↑ ↓）；添加、编辑、删除和排序都会先更新本页待保存设置，点击页面底部“保存并生效”后应用到采集器。列表顺序即首页与行情列表的展示顺序。
      </p>
    </div>
  );
}
