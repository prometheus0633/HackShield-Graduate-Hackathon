import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api } from '../api/client';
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

  const rows = claims.data ?? [];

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

      <Card>
        {claims.loading && !claims.data ? (
          <Loading />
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
                {[...rows]
                  .sort((a, b) => a.claim_id.localeCompare(b.claim_id))
                  .map((c) => (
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
          </div>
        )}
      </Card>
    </div>
  );
}
