import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { lazy, Suspense, useEffect } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";

import { AppLayout } from "./components/AppLayout";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { Skeleton, TableSkeleton } from "./components/Skeleton";
import { AdminPage } from "./features/admin/AdminPage";
import { DataHealthPage } from "./features/data-health/DataHealthPage";
import { MarketsListPage } from "./features/markets/MarketsListPage";
import { OverviewPage } from "./features/overview/OverviewPage";
import { C2CPage } from "./features/c2c/C2CPage";
import { NotFoundPage } from "./pages/NotFoundPage";

/** 详情页含 lightweight-charts，按路由懒加载，避免拖慢首屏。 */
const MarketDetailPage = lazy(async () => {
  const module = await import("./features/markets/MarketDetailPage");
  return { default: module.MarketDetailPage };
});

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 10_000,
      gcTime: 5 * 60_000,
      refetchOnWindowFocus: false,
      refetchOnReconnect: true,
      refetchIntervalInBackground: false,
    },
  },
});

function ScrollToTop() {
  const { pathname } = useLocation();
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [pathname]);
  return null;
}

function RouteFallback() {
  return (
    <div className="page route-loading" role="status" aria-label="正在加载页面">
      <Skeleton width="min(320px, 60%)" height="2.2rem" />
      <Skeleton width="min(480px, 80%)" height="0.85rem" />
      <div className="metrics-grid" aria-hidden="true">
        {Array.from({ length: 4 }, (_, index) => (
          <div className="metric-card" key={index}>
            <Skeleton width="45%" height="0.7rem" />
            <Skeleton width="60%" height="1.8rem" />
          </div>
        ))}
      </div>
      <section className="panel" aria-label="正在加载页面内容">
        <TableSkeleton rows={5} columns={6} label="正在加载页面内容" />
      </section>
    </div>
  );
}

function AppRoutes() {
  const location = useLocation();
  return (
    <AppLayout>
      <ScrollToTop />
      <ErrorBoundary resetKey={location.pathname}>
        <Suspense fallback={<RouteFallback />}>
          <Routes>
            <Route path="/" element={<OverviewPage />} />
            <Route path="/markets" element={<MarketsListPage />} />
            <Route path="/markets/:instId" element={<MarketDetailPage />} />
            <Route path="/c2c" element={<C2CPage />} />
            <Route path="/data" element={<DataHealthPage />} />
            <Route path="/admin" element={<AdminPage />} />
            {/* 旧书签：设置页已并入后台 */}
            <Route path="/settings" element={<Navigate to="/admin" replace />} />
            <Route path="*" element={<NotFoundPage />} />
          </Routes>
        </Suspense>
      </ErrorBoundary>
    </AppLayout>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AppRoutes />
      </BrowserRouter>
    </QueryClientProvider>
  );
}
