import type { ReactNode } from "react";
import { Link, NavLink } from "react-router-dom";

import { API_BASE_URL } from "../api/client";
import { cx } from "../lib/cx";
import { ConnectionStatus } from "./ConnectionStatus";
import {
  ChartIcon,
  CoinsIcon,
  DatabaseIcon,
  PulseIcon,
  SlidersIcon,
} from "./Icons";

const NAV_ITEMS = [
  { to: "/", label: "总览", icon: PulseIcon, end: true },
  { to: "/markets", label: "行情", icon: ChartIcon, end: false },
  { to: "/c2c", label: "C2C", icon: CoinsIcon, end: false },
  { to: "/data", label: "数据健康", icon: DatabaseIcon, end: false },
  { to: "/admin", label: "后台", icon: SlidersIcon, end: false },
] as const;

interface AppLayoutProps {
  children: ReactNode;
}

export function AppLayout({ children }: AppLayoutProps) {
  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">
        跳到主要内容
      </a>

      <header className="site-header">
        <div className="header-inner">
          <Link className="brand" to="/" aria-label="行情台首页">
            <span className="brand-text">
              <strong>行情台</strong>
            </span>
          </Link>

          <nav className="main-nav" aria-label="主导航">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) =>
                    cx("nav-link", isActive && "is-active")
                  }
                >
                  <Icon className="nav-icon" />
                  <span>{item.label}</span>
                </NavLink>
              );
            })}
          </nav>

          <ConnectionStatus />
        </div>
      </header>

      <main id="main-content" className="main-content" tabIndex={-1}>
        <div className="container">{children}</div>
      </main>

      <footer className="site-footer">
        <div className="footer-inner">
          <div className="footer-brand">
            <span>行情台 · 只读行情研究平台</span>
          </div>
          <p className="footer-note">数据仅供研究参考，不构成任何投资建议。</p>
          <p className="footer-api">
            API <code>{API_BASE_URL}</code>
          </p>
        </div>
      </footer>
    </div>
  );
}
