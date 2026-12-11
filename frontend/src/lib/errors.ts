/** 将 unknown 错误收敛为可展示的中文信息。 */
export function getErrorMessage(error: unknown): string {
  if (error instanceof Error && error.message.trim()) return error.message.trim();
  if (typeof error === "string" && error.trim()) return error.trim();
  return "发生未知错误，请稍后重试。";
}
