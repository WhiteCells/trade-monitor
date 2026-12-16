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
      <header className="page-header" aria-hidden="true">
        <div className="page-header-copy">
          <Skeleton width="120px" height="0.7rem" />
          <Skeleton width="min(280px, 60%)" height="1.9rem" />
          <Skeleton width="min(420px, 80%)" height="0.85rem" />
        </div>
      </header>
      <section className="panel" aria-label="正在加载页面内容">
        <div className="panel-header" aria-hidden="true">
          <div className="panel-heading">
            <Skeleton width="110px" height="0.95rem" />
            <Skeleton width="240px" height="0.75rem" />
          </div>
        </div>
        <TableSkeleton rows={6} columns={6} label="正在加载页面内容" />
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
