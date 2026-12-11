import { useEffect } from "react";

const BRAND = "行情台";

/** 页面级 document.title，卸载时恢复。 */
export function usePageTitle(title?: string): void {
  useEffect(() => {
    const previous = document.title;
    document.title = title ? `${title} · ${BRAND}` : BRAND;
    return () => {
      document.title = previous;
    };
  }, [title]);
}
