import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { NavLink, Outlet, useLocation } from 'react-router-dom';
import { api } from '../api/client';

interface PortalState {
  queueCount: number | undefined;
  refreshQueue: () => void;
}

const PortalContext = createContext<PortalState>({ queueCount: undefined, refreshQueue: () => undefined });

/** Lets any page tell the sidebar that the review queue may have changed. */
export const usePortal = () => useContext(PortalContext);

export function Layout() {
  const [backendUp, setBackendUp] = useState<boolean>();
  const [analyzer, setAnalyzer] = useState<string>();
  const [queueCount, setQueueCount] = useState<number>();
  const location = useLocation();

  const refreshQueue = useCallback(() => {
    api.reviewQueue().then((q) => setQueueCount(q.length)).catch(() => setQueueCount(undefined));
  }, []);

  useEffect(() => {
    const ping = () =>
      fetch('./actuator/health')
        .then((r) => setBackendUp(r.ok))
        .catch(() => setBackendUp(false));
    ping();
    api.system().then((s) => setAnalyzer(s.damage_analyzer)).catch(() => undefined);
    const timer = window.setInterval(ping, 15000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    refreshQueue();
    window.scrollTo(0, 0);
  }, [location.pathname, refreshQueue]);

  return (
    <PortalContext.Provider value={{ queueCount, refreshQueue }}>
      <div className="shell">
        <aside className="sidebar">
          <div className="brand">
            <div className="brand-mark">V</div>
            <div>
              <div className="brand-name">VeriClaim</div>
              <div className="brand-sub">Explainable claim decisions</div>
            </div>
          </div>
          <nav className="nav" aria-label="Main">
            <NavLink to="/" end>
              Overview
            </NavLink>
            <NavLink to="/claims">Claims</NavLink>
            <NavLink to="/submit">New claim</NavLink>
            <NavLink to="/review">
              <span>Review queue</span>
              {queueCount ? <span className="nav-count">{queueCount}</span> : null}
            </NavLink>
            <NavLink to="/system">System</NavLink>
          </nav>
          <div className="sidebar-foot">
            <div>
              <span className={`status-dot ${backendUp === false ? 'down' : 'up'}`} />
              {backendUp === undefined ? 'Checking backend…' : backendUp ? 'Backend online' : 'Backend offline'}
            </div>
            {analyzer && <div>Images: {analyzer}</div>}
            <div style={{ marginTop: 8 }}>HackShield E2 · Squad 2 agents</div>
          </div>
        </aside>
        <main className="main">
          <Outlet />
        </main>
      </div>
    </PortalContext.Provider>
  );
}
