import { useEffect, useRef, useState } from "react";

interface NumberInputProps {
  value: number | null;
  onChange: (value: number | null) => void;
  min?: number;
  max?: number;
  /** 取整（用于“根数/秒数”这类只能整数的字段）。 */
  integer?: boolean;
  className?: string;
  placeholder?: string;
  ariaLabel?: string;
  id?: string;
}

function format(value: number | null): string {
  return value === null || Number.isNaN(value) ? "" : String(value);
}

function parse(raw: string, { clamp, min, max, integer }: {
  clamp: boolean; min?: number; max?: number; integer: boolean;
}): number | null {
  const text = raw.trim();
  if (text === "" || text === "-" || text === "." || text === "-.") return null;
  const parsed = Number(text);
  if (!Number.isFinite(parsed)) return null;
  let next = parsed;
  if (clamp) {
    if (integer) next = Math.round(next);
    if (min !== undefined) next = Math.max(min, next);
    if (max !== undefined) next = Math.min(max, next);
  }
  return next;
}

/**
 * 数字输入框：本地保留用户输入的文本，避免受控 number 值在每次按键时
 * 被 Number() 改写（无法清空、输不进小数、前导 0 被吞）。
 * 合法数字即时上报，失焦时再取整/夹到 min–max。
 */
export function NumberInput({
  value, onChange, min, max, integer = false,
  className, placeholder, ariaLabel, id,
}: NumberInputProps) {
  const [text, setText] = useState(() => format(value));
  const focused = useRef(false);

  useEffect(() => {
    if (!focused.current) setText(format(value));
  }, [value]);

  return (
    <input
      id={id}
      className={className}
      type="text"
      inputMode={integer ? "numeric" : "decimal"}
      value={text}
      placeholder={placeholder}
      aria-label={ariaLabel}
      onFocus={() => { focused.current = true; }}
      onChange={(event) => {
        const raw = event.target.value;
        setText(raw);
        onChange(parse(raw, { clamp: false, min, max, integer }));
      }}
      onBlur={() => {
        focused.current = false;
        const next = parse(text, { clamp: true, min, max, integer });
        setText(format(next));
        onChange(next);
      }}
    />
  );
}
