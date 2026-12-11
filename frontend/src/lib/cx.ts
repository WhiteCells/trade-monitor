type ClassValue = string | false | null | undefined;

/** 极简 className 拼接，避免引入额外依赖。 */
export function cx(...values: ClassValue[]): string {
  return values.filter(Boolean).join(" ");
}
