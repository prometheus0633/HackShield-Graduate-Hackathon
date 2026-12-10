import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { api } from '../api/client';
import { Icon, type IconName } from './Icon';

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
  const [query, setQuery] = useState('');
  const location = useLocation();
  const navigate = useNavigate();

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

  const item = (to: string, icon: IconName, label: string, extra?: JSX.Element) => (
    <NavLink to={to} end={to === '/'}>
      <Icon name={icon} size={22} />
      <span className="nav-label">{label}</span>
      {extra}
      <span className="chev">
        <Icon name="chevron" size={16} />
      </span>
    </NavLink>
  );

  const search = (e: React.FormEvent) => {
    e.preventDefault();
    const q = query.trim();
    navigate(q ? `/claims?q=${encodeURIComponent(q)}` : '/claims');
  };

  return (
    <PortalContext.Provider value={{ queueCount, refreshQueue }}>
      <div className="shell">
        <aside className="sidebar">
          <Link to="/" className="brand" style={{ textDecoration: 'none' }}>
            <div className="brand-mark">
              <Icon name="shield" size={22} strokeWidth={2} />
            </div>
            <div className="brand-name">
              VeriClaim<span className="brand-ver">v.01</span>
            </div>
          </Link>
          <nav className="nav" aria-label="Main">
            {item('/', 'grid', 'Overview')}
            {item('/claims', 'file', 'Claims')}
            {item('/submit', 'plus', 'New claim')}
            {item('/review', 'user-check', 'Review queue', queueCount ? <span className="nav-count">{queueCount}</span> : undefined)}
            {item('/system', 'cpu', 'System')}
          </nav>
          <div className="promo">
            <p>Plug in the vision model to analyse real photos</p>
            <Link className="btn" to="/system">
              See how
            </Link>
          </div>
          <div className="profile">
            <div className="avatar">2A</div>
            <div style={{ minWidth: 0 }}>
              <div className="profile-name">Squad 2 agents</div>
              <div className="profile-sub">
                <span className={`status-dot ${backendUp === false ? 'down' : 'up'}`} />
                {backendUp === undefined ? 'Checking backend…' : backendUp ? 'Backend online' : 'Backend offline'}
              </div>
              {analyzer && <div className="profile-sub" title="Image analyzer in use">{analyzer}</div>}
            </div>
          </div>
        </aside>
        <main className="main">
          <header className="topbar">
            <div className="greeting">Hello, reviewer 👋🏼</div>
            <form className="search" onSubmit={search} role="search">
              <Icon name="search" size={18} />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search a claim id"
                aria-label="Search a claim id"
              />
            </form>
          </header>
          <Outlet />
        </main>
      </div>
    </PortalContext.Provider>
  );
}
