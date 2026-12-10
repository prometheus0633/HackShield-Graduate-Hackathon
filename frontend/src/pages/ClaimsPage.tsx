import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { api } from '../api/client';
import type { ClaimSummary } from '../api/types';
import { Icon } from '../components/Icon';
import { Card, DecisionBadge, Empty, ErrorNotice, Loading, RiskBadge, RouteBadge, Spinner } from '../components/ui';
import { usePortal } from '../components/Layout';
import { errorMessage, eur, ms, pct } from '../lib/format';
import { useAsync } from '../lib/useAsync';

export function ClaimsPage() {
  const claims = useAsync(() => api.claims());
  const [busy, setBusy] = useState<string>();
  const [error, setError] = useState<string>();
  const navigate = useNavigate();
  const { refreshQueue } = usePortal();
  const [params, setParams] = useSearchParams();
  const query = params.get('q') ?? '';
  const [sort, setSort] = useState<SortKey>('id');
  const [page, setPage] = useState(1);

  const run = async (what: 'synthetic' | 'sample') => {
    setBusy(what);
    setError(undefined);
    try {
      if (what === 'synthetic') await api.runAllSynthetic();
      else await api.runSample();
      await claims.reload();
      refreshQueue();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(undefined);
    }
  };

  const all = claims.data ?? [];
  const rows = useMemo(() => {
    const q = query.trim().toLowerCase();
    const filtered = q ? all.filter((c) => c.claim_id.toLowerCase().includes(q)) : all;
    return [...filtered].sort(sorters[sort]);
  }, [all, query, sort]);
  const pages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  useEffect(() => setPage(1), [query, sort]);
  const current = Math.min(page, pages);
  const shown = rows.slice((current - 1) * PAGE_SIZE, current * PAGE_SIZE);
  const setQuery = (value: string) => setParams(value ? { q: value } : {}, { replace: true });

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Claims</h1>
          <p className="sub">Every claim processed by this backend since it started. Open one to see its evidence, fraud signals and full trace.</p>
        </div>
        <div className="row">
          <button className="btn" onClick={() => run('sample')} disabled={!!busy}>
            {busy === 'sample' ? <Spinner /> : null} Run demo claim
          </button>
          <button className="btn" onClick={() => run('synthetic')} disabled={!!busy}>
            {busy === 'synthetic' ? <Spinner /> : null} Run the 4 test cases
          </button>
          <Link className="btn primary" to="/submit">
            New claim
          </Link>
        </div>
      </div>

      {error && <ErrorNotice message={error} />}
      {claims.error && <ErrorNotice message={claims.error} onRetry={claims.reload} />}

      <Card
        title="All claims"
        hint={<span className="hint-green">{all.length} processed since the backend started</span>}
        actions={
          <div className="toolbar">
            <label className="search">
              <Icon name="search" size={18} />
              <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search" aria-label="Filter claims by id" />
            </label>
            <label className="sort">
              Sort by :
              <select value={sort} onChange={(e) => setSort(e.target.value as SortKey)} aria-label="Sort claims">
                <option value="id">Claim id</option>
                <option value="fraud">Fraud score</option>
                <option value="confidence">Confidence</option>
                <option value="payout">Payout</option>
              </select>
            </label>
          </div>
        }
      >
        {claims.loading && !claims.data ? (
          <Loading />
        ) : all.length > 0 && rows.length === 0 ? (
          <Empty title={`No claim matches “${query}”`}>
            <button className="btn small" onClick={() => setQuery('')}>
              Clear search
            </button>
          </Empty>
        ) : rows.length === 0 ? (
          <Empty title="No claims processed yet">
            <p className="muted">Run the organisers' test cases or the demo claim to get started.</p>
          </Empty>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table className="table">
              <thead>
                <tr>
                  <th>Claim</th>
                  <th>Decision</th>
                  <th>Route</th>
                  <th>Fraud risk</th>
                  <th className="num">Payout</th>
                  <th className="num">Confidence</th>
                  <th className="num">Evidence</th>
                  <th className="num">Citations</th>
                  <th className="num">Time</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((c) => (
                    <tr key={c.claim_id} className="clickable" onClick={() => navigate(`/claims/${c.claim_id}`)}>
                      <td>
                        <Link to={`/claims/${c.claim_id}`} onClick={(e) => e.stopPropagation()}>
                          <b>{c.claim_id}</b>
                        </Link>
                      </td>
                      <td><DecisionBadge value={c.decision} /></td>
                      <td><RouteBadge value={c.route} /></td>
                      <td><RiskBadge value={c.fraud_risk} score={c.fraud_score} /></td>
                      <td className="num">{eur(c.eligible_amount_eur)}</td>
                      <td className="num">{pct(c.confidence)}</td>
                      <td className="num">{c.evidence_count}</td>
                      <td className="num">{c.citation_count}</td>
                      <td className="num">{ms(c.latency_ms)}</td>
                    </tr>
                ))}
              </tbody>
            </table>
            <div className="list-foot">
              <span>
                Showing data {(current - 1) * PAGE_SIZE + 1} to {Math.min(current * PAGE_SIZE, rows.length)} of {rows.length} entries
              </span>
              <div className="pager" aria-label="Pages">
                <button onClick={() => setPage(current - 1)} disabled={current === 1} aria-label="Previous page">
                  &lt;
                </button>
                {Array.from({ length: pages }, (_, i) => i + 1).map((n) => (
                  <button key={n} className={n === current ? 'active' : undefined} onClick={() => setPage(n)} aria-current={n === current ? 'page' : undefined}>
                    {n}
                  </button>
                ))}
                <button onClick={() => setPage(current + 1)} disabled={current === pages} aria-label="Next page">
                  &gt;
                </button>
              </div>
            </div>
          </div>
        )}
      </Card>
    </div>
  );
}

const PAGE_SIZE = 8;

type SortKey = 'id' | 'fraud' | 'confidence' | 'payout';

const sorters: Record<SortKey, (a: ClaimSummary, b: ClaimSummary) => number> = {
  id: (a, b) => a.claim_id.localeCompare(b.claim_id),
  fraud: (a, b) => b.fraud_score - a.fraud_score,
  confidence: (a, b) => b.confidence - a.confidence,
  payout: (a, b) => (b.eligible_amount_eur ?? -1) - (a.eligible_amount_eur ?? -1),
};
