/**
 * 统一图标出口：使用 Lucide 的真实图标集，而不是手绘路径。
 * 组件名保持不变，调用方无需修改；默认 1em 尺寸跟随字号。
 */
import {
  Activity,
  ArrowLeft,
  ChartCandlestick,
  ChevronRight,
  Coins,
  Database,
  GripVertical,
  Inbox,
  Search,
  SlidersHorizontal,
  TriangleAlert,
  type LucideIcon,
  type LucideProps,
} from "lucide-react";

export type IconProps = LucideProps;

function icon(Component: LucideIcon) {
  return function Icon({ size = "1em", strokeWidth = 1.8, ...props }: IconProps) {
    return (
      <Component
        size={size}
        strokeWidth={strokeWidth}
        aria-hidden="true"
        focusable="false"
        {...props}
      />
    );
  };
}

export const ArrowLeftIcon = icon(ArrowLeft);
export const ChevronRightIcon = icon(ChevronRight);
export const AlertIcon = icon(TriangleAlert);
export const SearchIcon = icon(Search);
export const PulseIcon = icon(Activity);
export const DatabaseIcon = icon(Database);
export const ChartIcon = icon(ChartCandlestick);
export const InboxIcon = icon(Inbox);
export const CoinsIcon = icon(Coins);
export const SlidersIcon = icon(SlidersHorizontal);
export const GripIcon = icon(GripVertical);
