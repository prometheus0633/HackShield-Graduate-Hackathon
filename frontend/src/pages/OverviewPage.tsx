import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api } from '../api/client';
import type { CaseOutcome, EvaluationReport } from '../api/types';
import { Card, ErrorNotice, Loading, Spinner, Stat, StatStrip } from '../components/ui';
import { usePortal } from '../components/Layout';
import { errorMessage, ms, num, pct } from '../lib/format';

const CACHE_KEY = 'vericlaim.lastEvaluation';

function cached(): EvaluationReport | undefined {
  try {
    const raw = sessionStorage.getItem(CACHE_KEY);
    return raw ? (JSON.parse(raw) as EvaluationReport) : undefined;
  } catch {
    return undefined;
  }
}

export function OverviewPage() {
  const [report, setReport] = useState<EvaluationReport | undefined>(cached);
  const [running, setRunning] = useState(false);
  const [sampleRunning, setSampleRunning] = useState(false);
  const [error, setError] = useState<string>();
  const navigate = useNavigate();
  const { refreshQueue } = usePortal();

  const evaluate = async () => {
    setRunning(true);
    setError(undefined);
    try {
      const r = await api.evaluate();
      setReport(r);
      sessionStorage.setItem(CACHE_KEY, JSON.stringify(r));
      refreshQueue();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setRunning(false);
    }
  };

  const runSample = async () => {
    setSampleRunning(true);
    setError(undefined);
    try {
      const claim = await api.runSample();
      navigate(`/claims/${claim.claim_id}`);
    } catch (e) {
      setError(errorMessage(e));
      setSampleRunning(false);
    }
  };

  useEffect(() => {
    if (!report) void evaluate();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const cm = report?.fraud_confusion_matrix;

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Every decision cites its evidence</h1>
          <p className="sub">
            VeriClaim reads a car-insurance claim, extracts the facts into an evidence store, and decides covered, not
            covered, or human review. Below: the organisers' four test claims, run live against their expected answers.
          </p>
        </div>
        <div className="row">
          <button className="btn" onClick={runSample} disabled={sampleRunning}>
            {sampleRunning ? <Spinner /> : null} Run demo claim
          </button>
          <button className="btn primary" onClick={evaluate} disabled={running}>
            {running ? <Spinner /> : null} {report ? 'Re-run evaluation' : 'Run evaluation'}
          </button>
        </div>
      </div>

      {error && <ErrorNotice message={error} onRetry={evaluate} />}
      {!report && running && <Loading label="Running the 4 supplied and 8 held-out cases…" />}

      {report && (
        <div className="stack">
          <StatStrip>
            <Stat icon="target" label="Decision accuracy" value={pct(report.decision_accuracy)} good={report.decision_accuracy === 1} note={`${report.case_count} cases`} />
            <Stat icon="route" tone="purple" label="Route accuracy" value={pct(report.route_accuracy)} good={report.route_accuracy === 1} note="automatic / human / fraud" />
            <Stat icon="shield" tone="amber" label="Fraud-risk accuracy" value={pct(report.fraud_risk_accuracy)} good={report.fraud_risk_accuracy === 1} note="low / medium / high / unknown" />
            <Stat icon="link" label="Citations resolved" value={pct(report.citation_resolution_rate)} good={report.citation_resolution_rate === 1} note={`${report.decisions_without_valid_citation} decision(s) without one`} />
            <Stat icon="users" tone="purple" label="Human review rate" value={pct(report.human_review_rate)} note="2 of 4 are designed to need a person" />
            <Stat icon="clock" tone="amber" label="Avg latency" value={ms(report.avg_latency_ms)} note={`p95 ${ms(report.p95_latency_ms)} · €${report.estimated_cost_per_claim_eur}/claim`} />
          </StatStrip>

          <Card
            title="Test cases against the organisers' expected answers"
            hint={<>Expected values read at runtime from <code>data/synthetic-dataset/expected-results.json</code></>}
          >
            <CasesTable cases={report.cases} />
          </Card>

          {report.holdout && (
            <Card
              title="Held-out cases, never used to build the rules"
              hint={
                <>
                  {report.holdout.case_count} claims in <code>data/holdout-dataset</code>, expected answers committed before the
                  first run. That blind run scored 6 of 8 fully correct (<code>results/holdout-first-run.json</code>); the two
                  bugs it found were fixed, so this live score is no longer blind.
                </>
              }
            >
              <div className="card-pad row" style={{ gap: 28, flexWrap: 'wrap', paddingTop: 6 }}>
                <span>Fully correct <b>{pct(report.holdout.fully_correct_rate)}</b></span>
                <span>Decision <b>{pct(report.holdout.decision_accuracy)}</b></span>
                <span>Route <b>{pct(report.holdout.route_accuracy)}</b></span>
                <span>Fraud risk <b>{pct(report.holdout.fraud_risk_accuracy)}</b></span>
                <span>Payout amount <b>{pct(report.holdout.eligible_amount_accuracy)}</b></span>
                <span>Fraud F1 <b>{num(report.holdout.fraud_f1, 2)}</b></span>
              </div>
              {report.holdout.misses.length > 0 && (
                <div className="card-pad" style={{ paddingTop: 0 }}>
                  <ErrorNotice message={`Misses: ${report.holdout.misses.join(' · ')}`} />
                </div>
              )}
              <CasesTable cases={report.holdout.cases} />
            </Card>
          )}

          <div className="grid-2">
            <Card title="Fraud detection" hint="Positive class: the organisers expect a fraud escalation" pad>
              {cm && (
                <div className="row" style={{ alignItems: 'stretch', gap: 24 }}>
                  <table className="table" style={{ width: 'auto' }}>
                    <thead>
                      <tr>
                        <th />
                        <th className="num">Flagged</th>
                        <th className="num">Not flagged</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td className="small muted">Fraud expected</td>
                        <td className="num"><b>{cm.true_positives}</b> <span className="small muted">TP</span></td>
                        <td className="num">{cm.false_negatives} <span className="small muted">FN</span></td>
                      </tr>
                      <tr>
                        <td className="small muted">No fraud expected</td>
                        <td className="num">{cm.false_positives} <span className="small muted">FP</span></td>
                        <td className="num"><b>{cm.true_negatives}</b> <span className="small muted">TN</span></td>
                      </tr>
                    </tbody>
                  </table>
                  <dl className="kv" style={{ gridTemplateColumns: '90px 1fr', alignContent: 'center' }}>
                    <dt>Precision</dt>
                    <dd>{num(report.fraud_precision, 2)}</dd>
                    <dt>Recall</dt>
                    <dd>{num(report.fraud_recall, 2)}</dd>
                    <dt>F1</dt>
                    <dd>{num(report.fraud_f1, 2)}</dd>
                  </dl>
                </div>
              )}
            </Card>
            <Card title="How to read this" pad>
              <ul className="small" style={{ margin: 0, paddingLeft: 18, display: 'grid', gap: 6, color: 'var(--ink-2)' }}>
                <li>The arbiter that decides sees only the evidence store, never the claim's files.</li>
                <li>A decision citing evidence that does not exist is withdrawn and sent to a person.</li>
                <li>A missing document gives fraud risk <b>unknown</b>, not high: it is not proof of fraud (clause C-03).</li>
                <li>The four supplied cases show the rules work as written; the held-out cases measure how they generalise.</li>
                <li>The fraud weights are set by hand, not learned: there is no labelled data to learn them from.</li>
              </ul>
              <p className="small muted" style={{ marginTop: 12 }}>Configuration: {report.configuration}</p>
            </Card>
          </div>

          {report.sensitivity && (
            <Card
              title="Do the decisions hinge on the hand-set weights?"
              hint={report.sensitivity.method}
              pad
            >
              <p style={{ marginTop: 0 }}>
                <b>{report.sensitivity.perturbations_with_changes}</b> of {report.sensitivity.runs} perturbations changed any of the{' '}
                {report.sensitivity.cases_per_run} cases.
              </p>
              <p className="small muted" style={{ marginBottom: 6 }}>Closest to a risk threshold, so the first to flip under a different weighting:</p>
              <div className="row" style={{ gap: 10, flexWrap: 'wrap' }}>
                {report.sensitivity.margins.slice(0, 4).map((m) => (
                  <span key={m.claim_id} className="chip">
                    {m.claim_id} · score {num(m.fraud_score, 3)} · {num(m.margin, 3)} from {num(m.nearest_threshold, 2)}
                  </span>
                ))}
              </div>
              {report.sensitivity.perturbations
                .filter((p) => p.changed_cases.length > 0)
                .map((p) => (
                  <p key={p.parameter + p.tested} className="small">
                    {p.parameter} {p.baseline} → {p.tested}: {p.changed_cases.join(', ')}
                  </p>
                ))}
            </Card>
          )}
        </div>
      )}
    </div>
  );
}

function Match({ ok, expected, actual }: { ok: boolean; expected?: string; actual: string }) {
  return (
    <span>
      <span className={`check-cell ${ok ? 'ok' : 'ko'}`}>{ok ? '✓' : '✗'}</span>{' '}
      {ok ? (
        <span>{actual.replace(/_/g, ' ')}</span>
      ) : (
        <span>
          <span className="muted">{(expected ?? 'not scored').replace(/_/g, ' ')}</span> → <b>{actual.replace(/_/g, ' ')}</b>
        </span>
      )}
    </span>
  );
}

function CasesTable({ cases }: { cases: CaseOutcome[] }) {
  const navigate = useNavigate();
  return (
    <div style={{ overflowX: 'auto' }}>
              <table className="table">
                <thead>
                  <tr>
                    <th>Claim</th>
                    <th>Decision (expected → actual)</th>
                    <th>Route</th>
                    <th>Fraud risk</th>
                    <th>Required clauses</th>
                    <th className="num">Fraud score</th>
                    <th className="num">Confidence</th>
                    <th className="num">Evidence</th>
                  </tr>
                </thead>
                <tbody>
                  {cases.map((c) => (
                    <tr key={c.claim_id} className="clickable" onClick={() => navigate(`/claims/${c.claim_id}`)}>
                      <td>
                        <Link to={`/claims/${c.claim_id}`} onClick={(e) => e.stopPropagation()}>
                          <b>{c.claim_id}</b>
                        </Link>
                      </td>
                      <td><Match ok={c.decision_matches} expected={c.expected_decision} actual={c.actual_decision} /></td>
                      <td><Match ok={c.route_matches} expected={c.expected_route} actual={c.actual_route} /></td>
                      <td><Match ok={c.fraud_risk_matches} expected={c.expected_fraud_risk} actual={c.actual_fraud_risk} /></td>
                      <td>
                        <span className={`check-cell ${c.citations_satisfied ? 'ok' : 'ko'}`}>{c.citations_satisfied ? '✓' : '✗'}</span>{' '}
                        <span className="small muted">{c.required_citations.join(', ')}</span>
                      </td>
                      <td className="num">{num(c.fraud_score, 3)}</td>
                      <td className="num">{num(c.confidence, 2)}</td>
                      <td className="num">{c.evidence_count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
  );
}
