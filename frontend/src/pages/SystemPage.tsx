import { useState } from 'react';
import { api, ApiError, reviewerToken } from '../api/client';
import { Card, ErrorNotice, Loading, Meter, Spinner, Stat, StatStrip } from '../components/ui';
import { errorMessage, ms, num, pct } from '../lib/format';
import { useAsync } from '../lib/useAsync';

export function SystemPage() {
  const metrics = useAsync(() => api.metrics());
  const system = useAsync(() => api.system());
  const rules = useAsync(() => api.fraudRules());
  const clauses = useAsync(() => api.clauses());
  const [resetting, setResetting] = useState(false);
  const [error, setError] = useState<string>();

  const reset = async () => {
    if (!reviewerToken.get()) {
      const entered = window.prompt('Reviewer token (VERICLAIM_REVIEWER_TOKEN, or the one printed in the backend log):');
      if (!entered) return;
      reviewerToken.set(entered);
    }
    setResetting(true);
    setError(undefined);
    try {
      metrics.setData(await api.resetMetrics());
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) reviewerToken.set('');
      setError(errorMessage(e));
    } finally {
      setResetting(false);
    }
  };

  const m = metrics.data;
  const maxWeight = Math.max(...(rules.data ?? []).map((r) => r.weight), 0.01);

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>System</h1>
          <p className="sub">Live counters since the backend started or since the last reset, and the rules the decisions are made from.</p>
        </div>
        <div className="row">
          <button className="btn" onClick={() => void metrics.reload()}>Refresh</button>
          <button className="btn" onClick={reset} disabled={resetting}>
            {resetting ? <Spinner /> : null} Reset counters
          </button>
        </div>
      </div>

      {(error || metrics.error) && <ErrorNotice message={error ?? metrics.error!} onRetry={metrics.reload} />}

      {!m ? (
        <Loading />
      ) : (
        <div className="stack">
          <StatStrip>
            <Stat icon="file" label="Claims processed" value={m.claims_processed} />
            <Stat icon="clock" tone="purple" label="Latency p50" value={ms(m.p50_latency_ms)} note={`avg ${ms(m.avg_latency_ms)}`} />
            <Stat icon="activity" tone="amber" label="Latency p95" value={ms(m.p95_latency_ms)} note={`max ${ms(m.max_latency_ms)}`} />
            <Stat icon="users" tone="purple" label="Human review rate" value={pct(m.human_review_rate)} note={`${pct(m.automatic_rate)} automatic`} />
            <Stat icon="link" label="Citations valid" value={pct(m.citation_validity_rate)} good={m.citation_validity_rate === 1} note={`${m.citations_checked} checked`} />
            <Stat icon="euro" tone="amber" label="Cost per claim" value={`€${m.estimated_cost_per_claim_eur}`} note={m.llm_enabled ? 'LLM enabled' : 'no paid model calls'} />
          </StatStrip>

          <div className="grid-2">
            <Card title="Agents" hint="Each runs in parallel; a failure is isolated and retried once">
              <table className="table">
                <thead>
                  <tr>
                    <th>Agent</th>
                    <th className="num">Runs</th>
                    <th className="num">Failures</th>
                    <th className="num">Failure rate</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(m.agent_invocations)
                    .sort(([a], [b]) => a.localeCompare(b))
                    .map(([agent, runs]) => (
                      <tr key={agent}>
                        <td className="mono">{agent}</td>
                        <td className="num">{runs}</td>
                        <td className="num">{m.agent_failures[agent] ?? 0}</td>
                        <td className="num">{pct(m.agent_failure_rate[agent] ?? 0, 1)}</td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </Card>
            <Card title="Integrity guards" hint="These should stay at zero">
              <table className="table">
                <tbody>
                  <Guard label="Decisions without a valid citation" value={m.decisions_without_valid_citation} />
                  <Guard label="Citations to unknown evidence" value={m.citations_unresolved} />
                  <Guard label="Citations that do not support their claim" value={m.citations_unsupported} />
                  <Guard label="Evidence-store schema violations" value={m.schema_violations} />
                  <Guard label="Regenerated outputs" value={m.regenerations} />
                </tbody>
              </table>
            </Card>
          </div>

          <div className="grid-2">
            <Card title="Fraud rule book" hint="Signals combine by noisy-OR: 1 − (1 − 0.12) × Π(1 − weight)">
              {rules.data ? (
                <table className="table">
                  <tbody>
                    {[...rules.data]
                      .sort((a, b) => b.weight - a.weight)
                      .map((r) => (
                        <tr key={r.id}>
                          <td style={{ width: '58%' }}>
                            <div className="mono small" style={{ color: 'var(--navy)' }}>{r.id}</div>
                            <div className="small muted">{r.description}</div>
                          </td>
                          <td style={{ verticalAlign: 'middle', width: '28%', minWidth: 110 }}>
                            <Meter value={r.weight / maxWeight} />
                          </td>
                          <td className="num" style={{ verticalAlign: 'middle' }}>{num(r.weight, 2)}</td>
                        </tr>
                      ))}
                  </tbody>
                </table>
              ) : (
                <Loading />
              )}
            </Card>
            <Card title="Contract clauses" hint="Parsed from the organisers' policy at startup">
              {clauses.data ? (
                <div>
                  {clauses.data.map((c) => (
                    <div key={c.clause_id} className="clause">
                      <div className="row" style={{ gap: 8 }}>
                        <span className="chip chip-clause" style={{ cursor: 'default' }}>{c.clause_id}</span>
                        <b>{c.title}</b>
                      </div>
                      <div className="small" style={{ marginTop: 6, color: 'var(--ink-2)' }}>{c.text}</div>
                    </div>
                  ))}
                </div>
              ) : (
                <Loading />
              )}
            </Card>
          </div>

          <Card title="Configuration" pad>
            {system.data ? (
              <dl className="kv">
                <dt>Agents</dt>
                <dd>{system.data.agents.join(' · ')}</dd>
                <dt>Image analyser</dt>
                <dd>
                  {system.data.damage_analyzer}{' '}
                  <span className="small muted">— set VERICLAIM_DAMAGE_ANALYZER_URL to plug in an external vision model</span>
                </dd>
                <dt>Language model</dt>
                <dd>{system.data.llm_enabled ? 'enabled (letter rewording only)' : 'disabled: the pipeline runs fully offline'}</dd>
                <dt>Evidence schema</dt>
                <dd className="mono small">{system.data.evidence_store_schema}</dd>
                <dt>Contract</dt>
                <dd className="mono small">{system.data.contract_source}</dd>
              </dl>
            ) : (
              <Loading />
            )}
          </Card>
        </div>
      )}
    </div>
  );
}

function Guard({ label, value }: { label: string; value: number }) {
  return (
    <tr>
      <td>{label}</td>
      <td className="num">
        <span className={`check-cell ${value === 0 ? 'ok' : 'ko'}`}>{value}</span>
      </td>
    </tr>
  );
}
