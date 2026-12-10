import { useEffect, useState, type FormEvent } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { api, reviewerToken } from '../api/client';
import type { Decision, ProcessedClaim } from '../api/types';
import { CitedText } from '../components/CitedText';
import { Card, DecisionBadge, Empty, ErrorNotice, Loading, RiskBadge, RouteBadge, Spinner, Stat, StatStrip } from '../components/ui';
import { usePortal } from '../components/Layout';
import { decisionLabel, errorMessage, eur, pct } from '../lib/format';
import { useAsync } from '../lib/useAsync';

export function ReviewPage() {
  const { claimId } = useParams();
  const queue = useAsync(() => api.reviewQueue());
  const reviews = useAsync(() => api.reviews());
  const agreement = useAsync(() => api.agreement());
  const navigate = useNavigate();
  const { refreshQueue } = usePortal();
  const [justSaved, setJustSaved] = useState<string>();

  const selectedId = claimId ?? queue.data?.[0]?.claim_id;
  const existing = reviews.data?.find((r) => r.claim_id === selectedId);

  const afterSave = async (id: string) => {
    setJustSaved(id);
    const [q] = await Promise.all([api.reviewQueue(), reviews.reload(), agreement.reload()]);
    queue.setData(q);
    refreshQueue();
    const next = q[0]?.claim_id;
    navigate(next ? `/review/${next}` : '/review', { replace: true });
  };

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Review queue</h1>
          <p className="sub">
            Claims the system would not decide alone. Fraud reviews come first. Your verdict is stored next to the machine's, never over it, so
            the two can be compared.
          </p>
        </div>
      </div>

      {justSaved && (
        <div className="notice success" style={{ marginBottom: 16 }}>
          Review of {justSaved} recorded. <Link to={`/claims/${justSaved}`}>Open the claim</Link>
        </div>
      )}
      {queue.error && <ErrorNotice message={queue.error} onRetry={queue.reload} />}

      <div className="grid-main" style={{ gridTemplateColumns: '300px minmax(0, 1fr)' }}>
        <Card title="Waiting" hint={queue.data ? `${queue.data.length} claim(s)` : undefined}>
          {queue.loading && !queue.data ? (
            <Loading />
          ) : !queue.data || queue.data.length === 0 ? (
            <Empty title="Queue is empty">
              <p className="small">
                Run the <Link to="/">test cases</Link> or submit a <Link to="/submit">what-if claim</Link> to fill it.
              </p>
            </Empty>
          ) : (
            <div>
              {queue.data.map((c) => (
                <Link
                  key={c.claim_id}
                  to={`/review/${c.claim_id}`}
                  style={{
                    display: 'block',
                    padding: '12px 16px',
                    borderBottom: '1px solid var(--line-2)',
                    background: c.claim_id === selectedId ? 'var(--navy-50)' : undefined,
                    color: 'inherit',
                    textDecoration: 'none',
                  }}
                >
                  <div className="row" style={{ justifyContent: 'space-between' }}>
                    <b>{c.claim_id}</b>
                    <RouteBadge value={c.route} />
                  </div>
                  <div className="row small muted" style={{ marginTop: 4, gap: 8 }}>
                    <RiskBadge value={c.fraud_risk} score={c.fraud_score} />
                    <span>confidence {pct(c.confidence)}</span>
                  </div>
                </Link>
              ))}
            </div>
          )}
        </Card>

        <div className="stack">
          {selectedId ? (
            <ReviewPanel key={selectedId} claimId={selectedId} existing={!!existing} onSaved={afterSave} />
          ) : (
            !queue.loading && (
              <Card pad>
                <Empty title="Nothing to review">Every routed claim has a recorded human decision.</Empty>
              </Card>
            )
          )}
        </div>
      </div>

      <div className="stack" style={{ marginTop: 16 }}>
        <StatStrip>
          <Stat icon="user-check" label="Claims reviewed" value={agreement.data?.reviewed ?? '—'} note={agreement.data ? `of ${agreement.data.total_claims} processed` : undefined} />
          <Stat icon="check" tone="purple" label="Agreed with the machine" value={agreement.data?.agreements ?? '—'} />
          <Stat
            icon="target"
            tone="amber"
            label="Agreement rate"
            value={agreement.data && agreement.data.reviewed > 0 ? pct(agreement.data.agreement_rate) : '—'}
            note="Measures how often a person confirms the machine's decision"
          />
        </StatStrip>
        <Card title="Recorded reviews">
          {!reviews.data || reviews.data.length === 0 ? (
            <Empty title="No review recorded yet" />
          ) : (
            <table className="table">
              <thead>
                <tr>
                  <th>Claim</th>
                  <th>Machine</th>
                  <th>Reviewer</th>
                  <th className="num">Approved</th>
                  <th>By</th>
                  <th>Rationale</th>
                  <th>Agrees</th>
                </tr>
              </thead>
              <tbody>
                {reviews.data.map((r) => (
                  <tr key={r.claim_id}>
                    <td><Link to={`/claims/${r.claim_id}`}><b>{r.claim_id}</b></Link></td>
                    <td><DecisionBadge value={r.machine_decision} /></td>
                    <td><DecisionBadge value={r.human_decision} /></td>
                    <td className="num">{eur(r.approved_amount_eur)}</td>
                    <td>{r.reviewer}</td>
                    <td className="small">{r.rationale}</td>
                    <td><span className={`check-cell ${r.agrees_with_machine ? 'ok' : 'ko'}`}>{r.agrees_with_machine ? '✓' : '✗'}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>
      </div>
    </div>
  );
}

function ReviewPanel({ claimId, existing, onSaved }: { claimId: string; existing: boolean; onSaved: (id: string) => Promise<void> }) {
  const claim = useAsync(() => api.claim(claimId), [claimId]);
  if (claim.loading && !claim.data) return <Card pad><Loading /></Card>;
  if (claim.error || !claim.data) return <ErrorNotice message={claim.error ?? 'Claim not found'} onRetry={claim.reload} />;
  return <ReviewForm claim={claim.data} existing={existing} onSaved={onSaved} />;
}

function ReviewForm({ claim, existing, onSaved }: { claim: ProcessedClaim; existing: boolean; onSaved: (id: string) => Promise<void> }) {
  const d = claim.decision;
  const navigate = useNavigate();
  const declared = claim.submission?.estimated_amount_eur ?? claim.submission?.incident?.estimated_amount_eur;
  const deductible = d.deductible_applied_eur ?? 0;
  const suggested = d.eligible_amount_eur ?? (declared !== undefined ? Math.max(0, declared - deductible) : undefined);

  const [decision, setDecision] = useState<Decision>(d.route === 'fraud_review' ? 'not_covered' : 'covered');
  const [amount, setAmount] = useState(suggested !== undefined ? String(suggested) : '');
  const [reviewer, setReviewer] = useState(() => localStorage.getItem('vericlaim.reviewer') ?? '');
  const [rationale, setRationale] = useState('');
  const [token, setToken] = useState(() => reviewerToken.get());
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string>();

  useEffect(() => {
    if (decision !== 'covered') return;
    if (amount === '' && suggested !== undefined) setAmount(String(suggested));
  }, [decision, amount, suggested]);

  const known = new Set(claim.evidence_store.evidences.map((e) => e.evidence_id));
  const toEvidence = () => navigate(`/claims/${claim.claim_id}`);

  const save = async (event: FormEvent) => {
    event.preventDefault();
    if (!rationale.trim()) {
      setError('Write a short rationale: reviews are audited too.');
      return;
    }
    setSaving(true);
    setError(undefined);
    try {
      localStorage.setItem('vericlaim.reviewer', reviewer);
      reviewerToken.set(token);
      const value = amount.trim() === '' ? undefined : Number(amount);
      await api.review(claim.claim_id, {
        decision,
        approved_amount_eur: decision === 'covered' && value !== undefined && Number.isFinite(value) ? Math.round(value) : undefined,
        reviewer: reviewer.trim() || undefined,
        rationale: rationale.trim(),
      });
      await onSaved(claim.claim_id);
    } catch (e) {
      setError(errorMessage(e));
      setSaving(false);
    }
  };

  const signals = claim.evidence_store.fraud.signal_details ?? [];
  const issues = claim.evidence_store.consistency.issues;

  return (
    <>
      <Card
        title={
          <span className="row" style={{ gap: 10 }}>
            {claim.claim_id} <DecisionBadge value={d.decision} /> <RouteBadge value={d.route} />
          </span>
        }
        actions={<Link className="btn small" to={`/claims/${claim.claim_id}`}>Full claim</Link>}
      >
        <div className="card-pad stack" style={{ gap: 12 }}>
          <div className="row small muted" style={{ gap: 16 }}>
            <span>Declared <b style={{ color: 'var(--ink)' }}>{eur(declared)}</b></span>
            <span>Fraud <RiskBadge value={d.fraud_risk} score={d.fraud_score} /></span>
            <span>Confidence <b style={{ color: 'var(--ink)' }}>{pct(d.confidence)}</b></span>
          </div>
          {d.explanation && (
            <p className="explanation">
              <CitedText text={d.explanation} known={known} onEvidence={toEvidence} onClause={toEvidence} />
            </p>
          )}
          {signals.length > 0 && (
            <div>
              <h3 style={{ marginBottom: 6 }}>Fraud signals</h3>
              <ul style={{ margin: 0, paddingLeft: 18, display: 'grid', gap: 4 }}>
                {signals.map((s) => (
                  <li key={s.signal_id}>
                    <b>{s.label}</b> <span className="small muted">(weight {s.weight.toFixed(2)})</span>
                    {s.rationale && (
                      <>
                        {' — '}
                        <CitedText text={s.rationale} known={known} onEvidence={toEvidence} onClause={toEvidence} />
                      </>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}
          {issues.length > 0 && (
            <div>
              <h3 style={{ marginBottom: 6 }}>Consistency: {claim.evidence_store.consistency.status}</h3>
              <ul style={{ margin: 0, paddingLeft: 18, display: 'grid', gap: 4 }}>
                {issues.map((i, n) => (
                  <li key={n} className="small">
                    <CitedText text={i} known={known} onEvidence={toEvidence} onClause={toEvidence} />
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </Card>

      <form className="card" onSubmit={save}>
        <div className="card-head">
          <h2>Your decision</h2>
          {existing && <span className="badge amber">Already reviewed: saving replaces that review</span>}
        </div>
        <div className="card-pad form-grid">
          <div className="field full">
            <label>Decision</label>
            <div className="row" style={{ gap: 8 }}>
              {(['covered', 'not_covered', 'undetermined'] as Decision[]).map((value) => (
                <label key={value} className="check" style={{ flex: 1 }}>
                  <input type="radio" name="decision" checked={decision === value} onChange={() => setDecision(value)} />
                  {decisionLabel[value]}
                </label>
              ))}
            </div>
          </div>
          <div className="field">
            <label htmlFor="approved">Approved amount (EUR)</label>
            <input
              id="approved"
              type="number"
              min={0}
              className="input"
              value={decision === 'covered' ? amount : ''}
              disabled={decision !== 'covered'}
              onChange={(e) => setAmount(e.target.value)}
            />
            <span className="help">
              {decision === 'covered' ? `Suggested: declared amount minus the ${eur(deductible)} deductible` : 'Only for a covered claim'}
            </span>
          </div>
          <div className="field">
            <label htmlFor="reviewer">Reviewer</label>
            <input id="reviewer" className="input" value={reviewer} onChange={(e) => setReviewer(e.target.value)} placeholder="Your name" />
          </div>
          <div className="field full">
            <label htmlFor="token">Reviewer token</label>
            <input
              id="token"
              type="password"
              autoComplete="off"
              className="input"
              value={token}
              onChange={(e) => setToken(e.target.value)}
              placeholder="VERICLAIM_REVIEWER_TOKEN, or the token printed in the backend log"
            />
            <span className="help">Only reviewers can record a decision. Kept for this browser tab only.</span>
          </div>
          <div className="field full">
            <label htmlFor="rationale">Rationale</label>
            <textarea
              id="rationale"
              className="textarea"
              value={rationale}
              onChange={(e) => setRationale(e.target.value)}
              placeholder="What you checked and why you decided this way"
            />
          </div>
        </div>
        <div className="card-pad row" style={{ borderTop: '1px solid var(--line-2)', justifyContent: 'flex-end' }}>
          {error && <div style={{ flex: 1 }}><ErrorNotice message={error} /></div>}
          <button type="submit" className="btn primary" disabled={saving}>
            {saving ? <Spinner /> : null} Record decision
          </button>
        </div>
      </form>
    </>
  );
}
