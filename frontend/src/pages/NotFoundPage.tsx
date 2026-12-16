import { Link } from "react-router-dom";

import { PageHeader } from "../components/PageHeader";
import { usePageTitle } from "../hooks/usePageTitle";

export function NotFoundPage() {
  usePageTitle("页面不存在");
  return (
    <div className="page page-notfound">
      <PageHeader
        eyebrow="404 NOT FOUND"
        title="页面不存在"
        description="你访问的地址可能已被移除、拼写有误，或尚未实现。"
        actions={
          <>
            <Link className="btn btn-primary" to="/">
              返回行情总览
            </Link>
            <Link className="btn btn-ghost" to="/markets">
              浏览行情
            </Link>
          </>
        }
      />
      <div className="notfound-art" aria-hidden="true">
        <span>4</span>
        <span className="notfound-zero">0</span>
        <span>4</span>
        <p>PAGE NOT FOUND</p>
      </div>
      <section className="panel notfound-panel">
        <h2>可以从这些入口继续</h2>
        <ul className="notfound-links">
          <li>
            <Link to="/">行情总览</Link>
            <span>查看标的与指标</span>
          </li>
          <li>
            <Link to="/markets">行情列表</Link>
            <span>进入 K 线与 9 个周期指标</span>
          </li>
          <li>
            <Link to="/data">数据健康</Link>
            <span>检查行数、延迟与缺口</span>
          </li>
          <li>
            <Link to="/admin">后台设置</Link>
            <span>调整采集参数与策略预设</span>
          </li>
        </ul>
      </section>
    </div>
  );
}
