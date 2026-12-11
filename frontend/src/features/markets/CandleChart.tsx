import {
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  HistogramSeries,
  createChart,
  type CandlestickData,
  type HistogramData,
  type IChartApi,
  type ISeriesApi,
  type UTCTimestamp,
} from "lightweight-charts";
import { useEffect, useMemo, useRef } from "react";

import type { Candle } from "../../api/types";
import { EmptyState } from "../../components/EmptyState";
import { normalizeTimestamp } from "../../lib/format";

interface CandleChartProps {
  candles: Candle[];
  instId: string;
  bar: string;
}

interface ChartPoint {
  time: UTCTimestamp;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

function isUsable(candle: Candle): boolean {
  return (
    Number.isFinite(candle.ts) &&
    Number.isFinite(candle.open) &&
    Number.isFinite(candle.high) &&
    Number.isFinite(candle.low) &&
    Number.isFinite(candle.close)
  );
}

/** 统一转为秒级时间戳，排序并去重，避免图表 setData 抛错。 */
function preparePoints(candles: Candle[]): ChartPoint[] {
  const seen = new Set<number>();
  return candles
    .filter(isUsable)
    .map((candle) => ({
      time: normalizeTimestamp(candle.ts) as UTCTimestamp,
      open: candle.open,
      high: candle.high,
      low: candle.low,
      close: candle.close,
      volume: Number.isFinite(candle.volume) ? candle.volume : 0,
    }))
    .sort((a, b) => a.time - b.time)
    .filter((point) => {
      if (point.time <= 0 || seen.has(point.time)) return false;
      seen.add(point.time);
      return true;
    });
}

function pricePrecision(close: number): number {
  const abs = Math.abs(close);
  if (abs >= 1_000) return 2;
  if (abs >= 1) return 4;
  if (abs >= 0.01) return 5;
  return 6;
}

export function CandleChart({ candles, instId, bar }: CandleChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candleSeriesRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const volumeSeriesRef = useRef<ISeriesApi<"Histogram"> | null>(null);

  const points = useMemo(() => preparePoints(candles), [candles]);

  const candleData = useMemo<CandlestickData<UTCTimestamp>[]>(
    () =>
      points.map((point) => ({
        time: point.time,
        open: point.open,
        high: point.high,
        low: point.low,
        close: point.close,
      })),
    [points],
  );

  const volumeData = useMemo<HistogramData<UTCTimestamp>[]>(
    () =>
      points.map((point) => ({
        time: point.time,
        value: point.volume,
        color:
          point.close >= point.open
            ? "rgba(52, 211, 153, 0.42)"
            : "rgba(251, 113, 133, 0.42)",
      })),
    [points],
  );

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const chart = createChart(container, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: "transparent" },
        textColor: "#8ea0b8",
        fontFamily:
          '-apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif',
      },
      grid: {
        vertLines: { color: "rgba(148, 163, 184, 0.08)" },
        horzLines: { color: "rgba(148, 163, 184, 0.08)" },
      },
      rightPriceScale: {
        borderColor: "rgba(148, 163, 184, 0.18)",
        scaleMargins: { top: 0.08, bottom: 0.24 },
      },
      timeScale: {
        borderColor: "rgba(148, 163, 184, 0.18)",
        timeVisible: true,
        secondsVisible: false,
        rightOffset: 3,
        barSpacing: 8,
      },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: {
          color: "rgba(56, 189, 248, 0.45)",
          width: 1,
          style: 3,
          labelBackgroundColor: "#0ea5e9",
        },
        horzLine: {
          color: "rgba(56, 189, 248, 0.45)",
          width: 1,
          style: 3,
          labelBackgroundColor: "#0ea5e9",
        },
      },
      localization: { locale: "zh-CN" },
    });

    const candleSeries = chart.addSeries(CandlestickSeries, {
      upColor: "#34d399",
      downColor: "#fb7185",
      borderVisible: false,
      wickUpColor: "#34d399",
      wickDownColor: "#fb7185",
      priceLineVisible: true,
      lastValueVisible: true,
    });

    const volumeSeries = chart.addSeries(HistogramSeries, {
      priceScaleId: "volume",
      priceFormat: { type: "volume" },
      priceLineVisible: false,
      lastValueVisible: false,
    });

    volumeSeries.priceScale().applyOptions({
      scaleMargins: { top: 0.82, bottom: 0 },
    });
    chart.priceScale("volume").applyOptions({ visible: false });

    chartRef.current = chart;
    candleSeriesRef.current = candleSeries;
    volumeSeriesRef.current = volumeSeries;

    return () => {
      chart.remove();
      chartRef.current = null;
      candleSeriesRef.current = null;
      volumeSeriesRef.current = null;
    };
  }, []);

  useEffect(() => {
    const series = candleSeriesRef.current;
    const volumeSeries = volumeSeriesRef.current;
    const chart = chartRef.current;
    if (!series || !volumeSeries || !chart) return;

    const last = points[points.length - 1];
    if (last) {
      const precision = pricePrecision(last.close);
      series.applyOptions({
        priceFormat: {
          type: "price",
          precision,
          minMove: 10 ** -precision,
        },
      });
    }

    series.setData(candleData);
    volumeSeries.setData(volumeData);
    if (points.length > 0) chart.timeScale().fitContent();
  }, [candleData, points, volumeData]);

  const summary =
    points.length > 0
      ? `${instId} ${bar} K 线图，共 ${points.length} 根，最新收盘价 ${points[points.length - 1]?.close ?? "—"}。`
      : `${instId} ${bar} K 线图暂无数据。`;

  return (
    <div className="chart-shell">
      <div
        ref={containerRef}
        className="chart-canvas"
        role="img"
        aria-label={summary}
      />
      {points.length === 0 ? (
        <div className="chart-overlay">
          <EmptyState
            title="该周期暂无 K 线数据"
            description="采集器可能尚未写入该周期，切换周期或稍后刷新。"
            compact
          />
        </div>
      ) : null}
      <p className="sr-only">{summary}</p>
    </div>
  );
}
