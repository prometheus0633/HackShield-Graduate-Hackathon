import { useEffect, useMemo, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { api } from '../api/client';
import type { Attachment, Evidence, HumanReview, ProcessedClaim, SourceType } from '../api/types';
import { CitedText, EvidenceChip } from '../components/CitedText';
import { Card, DecisionBadge, Empty, ErrorNotice, FraudGauge, Loading, Meter, RiskBadge, RouteBadge, Spinner } from '../components/ui';
import { usePortal } from '../components/Layout';
import {
  decisionLabel,
  errorMessage,
  eur,
  formatValue,
  humanize,
  modalityLabel,
  modalityOrder,
  ms,
  num,
  pct,
  stepLabel,
} from '../lib/format';
import { useAsync } from '../lib/useAsync';

type Tab = 'evidence' | 'fraud' | 'clauses' | 'consistency' | 'trace' | 'attachments' | 'letter' | 'raw';

export function ClaimDetailPage() {
  const { claimId = '' } = useParams();
  const claim = useAsync(() => api.claim(claimId), [claimId]);
  const reviews = useAsync(() => api.reviews(), [claimId]);
  const [tab, setTab] = useState<Tab>('evidence');
  const [flash, setFlash] = useState<string>();
  const [rerunning, setRerunning] = useState(false);
  const [rerunError, setRerunError] = useState<string>();
  const { refreshQueue } = usePortal();

  const review = reviews.data?.find((r) => r.claim_id === claimId);

  const showEvidence = (id: string) => {
    setTab('evidence');
    setFlash(id);
  };
  const showClause = (id: string) => {
    setTab('clauses');
    setFlash(id);
  };

  useEffect(() => {
    if (!flash) return;
    const el = document.getElementById(`anchor-${flash}`);
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
    const timer = window.setTimeout(() => setFlash(undefined), 2200);
    return () => window.clearTimeout(timer);
  }, [flash, tab]);

  const rerun = async () => {
    setRerunning(true);
    setRerunError(undefined);
    try {
      const fresh = claimId.startsWith('CLM-SYN-')
        ? await api.runSynthetic(claimId)
        : claimId === 'CLM-DEMO-001'
          ? await api.runSample()
          : undefined;
      if (fresh) claim.setData(fresh);
      refreshQueue();
    } catch (e) {
      setRerunError(errorMessage(e));
    } finally {
      setRerunning(false);
    }
  };

  if (claim.loading && !claim.data) return <div className="page"><Loading /></div>;
  if (claim.error || !claim.data) {
    return (
      <div className="page">
        <div className="crumb"><Link to="/claims">Claims</Link> /</div>
        <ErrorNotice message={claim.error ?? 'Claim not found.'} onRetry={claim.reload} />
        <p className="small muted" style={{ marginTop: 12 }}>
          Claims live in memory: after a backend restart, run the test cases again from the <Link to="/">overview</Link>.
        </p>
      </div>
    );
  }

  const data = claim.data;
  const canRerun = claimId.startsWith('CLM-SYN-') || claimId === 'CLM-DEMO-001';

  return (
    <div className="page">
      <div className="crumb"><Link to="/claims">Claims</Link> / {claimId}</div>
      <div className="page-head">
        <div>
          <h1>{claimId}</h1>
          <p className="sub">
            <ClaimHeadline claim={data} />
          </p>
        </div>
        <div className="row">
          {canRerun && (
            <button className="btn" onClick={rerun} disabled={rerunning}>
              {rerunning ? <Spinner /> : null} Re-run pipeline
            </button>
          )}
          {data.decision.route !== 'automatic' && !review && (
            <Link className="btn primary" to={`/review/${claimId}`}>
              Review this claim
            </Link>
          )}
        </div>
      </div>

      <div className="stack">
        {rerunError && <ErrorNotice message={rerunError} />}
        <Verdict claim={data} />
        {review && <ReviewBanner review={review} />}
        <Problems claim={data} />

        <Card title="Why" hint="The arbiter's explanation. Click any id to see the evidence behind it.">
          <div className="card-pad stack" style={{ gap: 14 }}>
            <p className="explanation">
              {data.decision.explanation ? (
                <CitedText
                  text={data.decision.explanation}
                  known={new Set(data.evidence_store.evidences.map((e) => e.evidence_id))}
                  onEvidence={showEvidence}
                  onClause={showClause}
                />
              ) : (
                <span className="muted">No explanation was produced.</span>
              )}
            </p>
            <Citations claim={data} onEvidence={showEvidence} onClause={showClause} />
          </div>
        </Card>

        <section className="card">
          <div className="tabs" role="tablist">
            <TabButton id="evidence" tab={tab} setTab={setTab} label="Evidence" count={data.evidence_store.evidences.length} />
            <TabButton id="fraud" tab={tab} setTab={setTab} label="Fraud signals" count={data.evidence_store.fraud.signal_details?.length ?? 0} />
            <TabButton id="clauses" tab={tab} setTab={setTab} label="Contract clauses" count={data.decision.clause_findings?.filter((c) => c.applicable).length ?? 0} />
            <TabButton id="consistency" tab={tab} setTab={setTab} label="Consistency" count={data.evidence_store.consistency.issues.length} />
            <TabButton id="trace" tab={tab} setTab={setTab} label="Pipeline trace" count={data.decision.trace?.steps.length ?? 0} />
            <TabButton id="attachments" tab={tab} setTab={setTab} label="Attachments" count={data.submission?.attachments?.length ?? 0} />
            <TabButton id="letter" tab={tab} setTab={setTab} label="Customer letter" />
            <TabButton id="raw" tab={tab} setTab={setTab} label="Evidence store JSON" />
          </div>
          {tab === 'evidence' && <EvidenceTab claim={data} flash={flash} />}
          {tab === 'fraud' && <FraudTab claim={data} onEvidence={showEvidence} />}
          {tab === 'clauses' && <ClausesTab claim={data} flash={flash} onEvidence={showEvidence} />}
          {tab === 'consistency' && <ConsistencyTab claim={data} onEvidence={showEvidence} onClause={showClause} />}
          {tab === 'trace' && <TraceTab claim={data} onEvidence={showEvidence} />}
          {tab === 'attachments' && <AttachmentsTab claim={data} onEvidence={showEvidence} />}
          {tab === 'letter' && <LetterTab claim={data} />}
          {tab === 'raw' && <RawTab claim={data} />}
        </section>
      </div>
    </div>
  );
}

function ClaimHeadline({ claim }: { claim: ProcessedClaim }) {
  const s = claim.submission;
  const amount = s?.estimated_amount_eur ?? s?.incident?.estimated_amount_eur;
  const policy = s?.policy_id ?? s?.policy?.policy_id;
  const typeEv = claim.evidence_store.evidences.find((e) => e.evidence_id === 'ev-form-incident-type');
  const type = s?.incident?.type ?? (typeEv?.attributes?.incident_type as string | undefined);
  const parts = [
    policy && `Policy ${policy}`,
    s?.incident?.date && `incident on ${s.incident.date}`,
    type && type.replace(/_/g, ' '),
    amount !== undefined && `${eur(amount)} declared`,
  ].filter(Boolean);
  return (
    <>
      {parts.join(' · ')}
      {s?.incident?.description && (
        <>
          <br />
          <span style={{ fontStyle: 'italic' }}>“{s.incident.description}”</span>
        </>
      )}
    </>
  );
}

function Verdict({ claim }: { claim: ProcessedClaim }) {
  const d = claim.decision;
  const fraud = claim.evidence_store.fraud;
  return (
    <section className="card verdict">
      <div>
        <div className="label">Decision</div>
        <div className="row" style={{ marginTop: 8 }}>
          <DecisionBadge value={d.decision} large />
          <RouteBadge value={d.route} large />
        </div>
        <div className="small muted" style={{ marginTop: 8 }}>
          {d.route === 'automatic'
            ? 'Decided automatically: the evidence is complete and consistent.'
            : d.route === 'fraud_review'
              ? 'Sent to a fraud investigator. A fraud signal is not proof (clause C-04).'
              : 'Sent to a claims handler: the evidence does not support an automatic decision.'}
        </div>
      </div>
      <div>
        <div className="label">Payout</div>
        <div className="big">{eur(d.eligible_amount_eur)}</div>
        <div className="small muted">
          {d.eligible_amount_eur === undefined
            ? 'No amount: decided after human review'
            : d.decision === 'not_covered'
              ? 'Nothing payable under this policy'
              : d.deductible_applied_eur !== undefined
                ? `after the ${eur(d.deductible_applied_eur)} deductible`
                : 'no deductible applied'}
        </div>
      </div>
      <div>
        <div className="label">Fraud risk</div>
        <div style={{ marginTop: 8 }}>
          <RiskBadge value={d.fraud_risk} score={d.fraud_score} />
        </div>
        <div style={{ marginTop: 10 }}>
          <FraudGauge score={d.fraud_score} assessable={fraud.assessable !== false} />
        </div>
      </div>
      <div>
        <div className="label">Confidence</div>
        <div className="big">{pct(d.confidence)}</div>
        <div style={{ marginTop: 8 }}>
          <Meter value={d.confidence} color={d.confidence >= 0.7 ? 'var(--green)' : 'var(--amber)'} />
        </div>
        <div className="small muted" style={{ marginTop: 6 }}>Automatic decisions need at least 70%</div>
      </div>
    </section>
  );
}

function ReviewBanner({ review }: { review: HumanReview }) {
  return (
    <div className={`notice ${review.agrees_with_machine ? 'success' : 'warn'}`}>
      <div>
        <b>Human review recorded:</b> {decisionLabel[review.human_decision]}
        {review.approved_amount_eur !== undefined ? `, ${eur(review.approved_amount_eur)} approved` : ''} by {review.reviewer ?? 'unknown'}.{' '}
        {review.agrees_with_machine ? 'Agrees with the machine decision.' : `Overrides the machine decision (${decisionLabel[review.machine_decision]}).`}
        {review.rationale && <div style={{ marginTop: 4 }}>“{review.rationale}”</div>}
      </div>
    </div>
  );
}

function Problems({ claim }: { claim: ProcessedClaim }) {
  const errors = (claim.decision.error_states ?? []).filter((s) => s !== 'needs_human_review');
  const intake = claim.intake;
  const items: string[] = [
    ...intake.errors.map((e) => `Intake error: ${e}`),
    ...intake.warnings.map((w) => `Intake warning: ${w}`),
    ...(intake.missing_attachments ?? []).map((m) => `Missing attachment: ${m}`),
    ...(intake.unsupported_attachments ?? []).map((u) => `Unsupported attachment: ${u}`),
    ...errors.map((e) => `Error state: ${humanize(e)}`),
    ...(claim.schema_validation && !claim.schema_validation.valid ? claim.schema_validation.violations.map((v) => `Schema violation: ${v}`) : []),
  ];
  if (items.length === 0) return null;
  return (
    <div className="notice warn">
      <div>
        <b>Points of attention</b>
        <ul style={{ margin: '4px 0 0', paddingLeft: 18 }}>
          {items.map((i, n) => (
            <li key={n}>{i}</li>
          ))}
        </ul>
      </div>
    </div>
  );
}

function Citations({ claim, onEvidence, onClause }: { claim: ProcessedClaim; onEvidence: (id: string) => void; onClause: (id: string) => void }) {
  const known = new Set(claim.evidence_store.evidences.map((e) => e.evidence_id));
  const check = claim.citation_check;
  return (
    <div>
      <div className="row small muted" style={{ marginBottom: 8 }}>
        <span>
          <b style={{ color: 'var(--ink-2)' }}>{claim.decision.citations.length} citations</b>
          {check ? ` · ${check.checked - check.unknown.length}/${check.checked} resolve to real evidence` : ''}
        </span>
        {check && (
          <span className={`badge ${check.valid ? 'green' : 'red'}`}>{check.valid ? 'Citation check passed' : 'Citation check failed'}</span>
        )}
      </div>
      <div className="row" style={{ gap: 6 }}>
        {claim.decision.citations.map((c) =>
          /^C-\d+$/.test(c) ? (
            <EvidenceChip key={c} id={c} onClick={onClause} />
          ) : (
            <EvidenceChip key={c} id={c} onClick={onEvidence} missing={!known.has(c)} />
          ),
        )}
      </div>
    </div>
  );
}

function TabButton({ id, tab, setTab, label, count }: { id: Tab; tab: Tab; setTab: (t: Tab) => void; label: string; count?: number }) {
  return (
    <button role="tab" aria-selected={tab === id} className={`tab${tab === id ? ' active' : ''}`} onClick={() => setTab(id)}>
      {label}
      {count !== undefined && <span className="count">{count}</span>}
    </button>
  );
}

/* ------------------------------ tabs ------------------------------ */

function EvidenceTab({ claim, flash }: { claim: ProcessedClaim; flash?: string }) {
  const cited = new Set(claim.decision.citations);
  const groups = useMemo(() => {
    const by = new Map<SourceType, Evidence[]>();
    for (const e of claim.evidence_store.evidences) {
      by.set(e.source_type, [...(by.get(e.source_type) ?? []), e]);
    }
    return modalityOrder.filter((m) => by.has(m)).map((m) => [m, by.get(m)!] as const);
  }, [claim]);

  if (groups.length === 0) return <Empty title="No evidence extracted">The intake step rejected this file before any agent ran.</Empty>;

  return (
    <div>
      <div className="notice info" style={{ margin: 16 }}>
        This store is the arbiter's only input: it never opens the claim's files. Items marked ● are cited by the decision.
      </div>
      {groups.map(([modality, items]) => (
        <div key={modality}>
          <div className="modality-head">
            <span>{modalityLabel[modality]}</span>
            <span>{items.length}</span>
          </div>
          {items.map((e) => (
            <div
              key={e.evidence_id}
              id={`anchor-${e.evidence_id}`}
              className={`evidence-row${flash === e.evidence_id ? ' flash' : ''}${cited.has(e.evidence_id) ? ' cited' : ''}`}
            >
              <div>
                <div className="ev-id">{e.evidence_id}</div>
                {e.source_ref && <div className="ev-src">{e.source_ref}</div>}
              </div>
              <div>
                <div>{e.claim}</div>
                {e.attributes && Object.keys(e.attributes).length > 0 && (
                  <div className="ev-attrs">
                    {Object.entries(e.attributes).map(([k, v]) => (
                      <span key={k}>
                        {humanize(k)}: <b>{formatValue(v)}</b>
                      </span>
                    ))}
                  </div>
                )}
              </div>
              <div style={{ textAlign: 'right' }}>
                <div className="small muted">confidence</div>
                <b>{pct(e.confidence)}</b>
              </div>
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}

function FraudTab({ claim, onEvidence }: { claim: ProcessedClaim; onEvidence: (id: string) => void }) {
  const fraud = claim.evidence_store.fraud;
  const details = fraud.signal_details ?? [];
  const known = new Set(claim.evidence_store.evidences.map((e) => e.evidence_id));
  // Recover the portfolio base rate from the score itself: score = 1 - (1 - base) * Π(1 - wᵢ).
  const product = details.reduce((p, s) => p * (1 - s.weight), 1);
  const base = details.length === 0 ? fraud.score : 1 - (1 - fraud.score) / product;
  let running = base;
  const steps = details.map((s) => {
    const before = running;
    running = 1 - (1 - running) * (1 - s.weight);
    return { signal: s, before, after: running };
  });

  return (
    <div>
      <div className="card-pad" style={{ borderBottom: '1px solid var(--line-2)' }}>
        <div className="row" style={{ justifyContent: 'space-between', marginBottom: 12 }}>
          <div>
            <h3>Fraud score {num(fraud.score, 3)}</h3>
            <div className="small muted">
              Seven weighted rules; fired signals combine as 1 − (1 − base) × Π(1 − weight). Base rate {num(base, 2)}: no claim is ever scored zero risk.
            </div>
          </div>
          <RiskBadge value={fraud.risk ?? claim.decision.fraud_risk} />
        </div>
        <FraudGauge score={fraud.score} assessable={fraud.assessable !== false} />
      </div>
      {fraud.assessable === false && (
        <div className="notice info" style={{ margin: 16 }}>
          Fraud is not assessable on this file because required evidence is missing. Missing evidence is not proof of fraud (clause C-03), so the
          risk is reported as unknown rather than high.
        </div>
      )}
      {details.length === 0 ? (
        <Empty title="No fraud rule fired">The score is the portfolio base rate.</Empty>
      ) : (
        <div>
          <div className="card-pad" style={{ borderBottom: '1px solid var(--line-2)' }}>
            <div className="small muted" style={{ marginBottom: 10 }}>How each signal moved the score</div>
            <div style={{ display: 'grid', gap: 6 }}>
              <ContributionRow label="Portfolio base rate" from={0} to={base} grey />
              {steps.map((s) => (
                <ContributionRow key={s.signal.signal_id} label={s.signal.label} from={s.before} to={s.after} />
              ))}
            </div>
          </div>
          {steps.map(({ signal }) => (
            <div key={signal.signal_id} className="signal">
              <div className="signal-top">
                <div>
                  <b>{signal.label}</b> <span className="mono small muted">{signal.signal_id}</span>
                </div>
                <span className="badge plain grey">weight {num(signal.weight, 2)}</span>
              </div>
              {signal.rationale && (
                <div style={{ marginTop: 4 }}>
                  <CitedText text={signal.rationale} known={known} onEvidence={onEvidence} />
                </div>
              )}
              {signal.evidence_refs && signal.evidence_refs.length > 0 && (
                <div className="row" style={{ gap: 6, marginTop: 8 }}>
                  <span className="small muted">compared:</span>
                  {signal.evidence_refs.map((r) => (
                    <EvidenceChip key={r} id={r} onClick={onEvidence} />
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function ContributionRow({ label, from, to, grey }: { label: string; from: number; to: number; grey?: boolean }) {
  return (
    <div style={{ display: 'grid', gridTemplateColumns: '220px 1fr 70px', gap: 12, alignItems: 'center' }}>
      <span className="small" style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
        {label}
      </span>
      <div style={{ position: 'relative', height: 14, background: 'var(--line-2)', borderRadius: 3 }}>
        <div style={{ position: 'absolute', left: '35%', top: -2, bottom: -2, borderLeft: '1px dashed #c8ccd4' }} />
        <div style={{ position: 'absolute', left: '65%', top: -2, bottom: -2, borderLeft: '1px dashed #c8ccd4' }} />
        <div
          style={{
            position: 'absolute',
            left: `${from * 100}%`,
            width: `${Math.max(0.4, (to - from) * 100)}%`,
            top: 0,
            bottom: 0,
            borderRadius: 3,
            background: grey ? '#b9bec7' : 'var(--navy)',
          }}
        />
      </div>
      <span className="small mono" style={{ textAlign: 'right' }}>
        {grey ? num(to, 2) : `+${num(to - from, 3)}`}
      </span>
    </div>
  );
}

function ClausesTab({ claim, flash, onEvidence }: { claim: ProcessedClaim; flash?: string; onEvidence: (id: string) => void }) {
  const findings = [...(claim.decision.clause_findings ?? [])].sort(
    (a, b) => Number(b.applicable) - Number(a.applicable) || a.clause_id.localeCompare(b.clause_id),
  );
  if (findings.length === 0) return <Empty title="No clause analysed" />;
  return (
    <div>
      {findings.map((c) => (
        <div
          key={c.clause_id}
          id={`anchor-${c.clause_id}`}
          className={`clause${c.applicable ? '' : ' inactive'}`}
          style={flash === c.clause_id ? { background: '#fff8db' } : undefined}
        >
          <div className="signal-top">
            <div className="row" style={{ gap: 8 }}>
              <span className="chip chip-clause" style={{ cursor: 'default' }}>{c.clause_id}</span>
              <b>{c.title}</b>
            </div>
            <div className="row" style={{ gap: 8 }}>
              <span className="small muted">match {num(c.retrieval_score, 2)}</span>
              <span className={`badge ${c.applicable ? 'blue' : 'grey'}`}>{c.applicable ? 'Applies' : 'Does not apply'}</span>
            </div>
          </div>
          {c.reason && <div style={{ marginTop: 6 }}>{c.reason}</div>}
          {c.supporting_evidence && c.supporting_evidence.length > 0 && (
            <div className="row" style={{ gap: 6, marginTop: 8 }}>
              <span className="small muted">based on:</span>
              {c.supporting_evidence.map((r) => (
                <EvidenceChip key={r} id={r} onClick={onEvidence} />
              ))}
            </div>
          )}
          {c.snippet && <div className="quote">{c.snippet}</div>}
        </div>
      ))}
    </div>
  );
}

function ConsistencyTab({ claim, onEvidence, onClause }: { claim: ProcessedClaim; onEvidence: (id: string) => void; onClause: (id: string) => void }) {
  const c = claim.evidence_store.consistency;
  const tone = c.status === 'consistent' ? 'green' : c.status === 'ambiguous' ? 'amber' : 'red';
  const known = new Set(claim.evidence_store.evidences.map((e) => e.evidence_id));
  return (
    <div className="card-pad stack">
      <div className="row">
        <span className={`badge ${tone} lg`}>{c.status}</span>
        <span className="small muted">
          {c.status === 'consistent'
            ? 'The documents agree with each other.'
            : c.status === 'ambiguous'
              ? 'Something does not line up, but the file is too incomplete to call it a contradiction.'
              : 'At least two documents contradict each other.'}
        </span>
      </div>
      {c.issues.length > 0 && (
        <ol style={{ margin: 0, paddingLeft: 20, display: 'grid', gap: 8 }}>
          {c.issues.map((issue, i) => (
            <li key={i}>
              <CitedText text={issue} known={known} onEvidence={onEvidence} onClause={onClause} />
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

function TraceTab({ claim, onEvidence }: { claim: ProcessedClaim; onEvidence: (id: string) => void }) {
  const trace = claim.decision.trace;
  const [open, setOpen] = useState<string>();
  if (!trace) return <Empty title="No trace recorded" />;
  return (
    <div>
      <div className="card-pad row small muted" style={{ borderBottom: '1px solid var(--line-2)', gap: 18 }}>
        <span>Total <b style={{ color: 'var(--ink)' }}>{ms(trace.total_duration_ms)}</b></span>
        <span>Image analyser <b style={{ color: 'var(--ink)' }}>{trace.damage_analyzer ?? '—'}</b></span>
        <span>LLM used <b style={{ color: 'var(--ink)' }}>{trace.llm_used ? 'yes' : 'no'}</b></span>
        <span>Schema violations <b style={{ color: 'var(--ink)' }}>{trace.schema_violations}</b></span>
        <span>Regenerations <b style={{ color: 'var(--ink)' }}>{trace.regenerations}</b></span>
        <span>Est. cost <b style={{ color: 'var(--ink)' }}>€{trace.estimated_cost_eur}</b></span>
      </div>
      <ol className="timeline">
        {trace.steps.map((s, i) => {
          const { n, name } = stepLabel(s.step);
          const produced = s.produced_evidence ?? [];
          const key = `${s.step}-${i}`;
          return (
            <li key={key}>
              <div className={`tl-dot ${s.status}`} title={s.status}>{n}</div>
              <div>
                <div className="tl-name">
                  {name} {s.status !== 'ok' && <span className="badge amber" style={{ marginLeft: 6 }}>{s.status}</span>}
                </div>
                {s.detail && <div className="tl-detail">{s.detail}</div>}
                {produced.length > 0 && (
                  <div style={{ marginTop: 6 }}>
                    <button className="btn ghost small" onClick={() => setOpen(open === key ? undefined : key)}>
                      {open === key ? 'Hide' : 'Show'} {produced.length} evidence item{produced.length > 1 ? 's' : ''}
                    </button>
                    {open === key && (
                      <div className="row" style={{ gap: 6, marginTop: 6 }}>
                        {produced.map((p) => (
                          <EvidenceChip key={p} id={p} onClick={/^C-\d+$/.test(p) ? undefined : onEvidence} />
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>
              <div className="tl-meta">
                {ms(s.duration_ms)}
                {s.attempts && s.attempts > 1 ? <div>{s.attempts} attempts</div> : null}
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

function attachmentPath(a: Attachment | string): string {
  return typeof a === 'string' ? a : a.path ?? '';
}

function fileNameOf(path: string): string {
  const parts = path.split(/[\\/]/);
  return parts[parts.length - 1] ?? path;
}

function AttachmentsTab({ claim, onEvidence }: { claim: ProcessedClaim; onEvidence: (id: string) => void }) {
  const attachments = claim.submission?.attachments ?? [];
  const missing = new Set((claim.intake.missing_attachments ?? []).map(fileNameOf));
  if (attachments.length === 0) {
    return <Empty title="No attachments">This claim came with no photos or documents, so its damage cannot be verified automatically.</Empty>;
  }
  return (
    <div className="attach-grid">
      {attachments.map((a, i) => {
        const path = attachmentPath(a);
        const name = fileNameOf(path);
        const isImage = /\.(svg|png|jpe?g|webp)$/i.test(name);
        const isText = /\.(txt|md)$/i.test(name);
        const evidence = claim.evidence_store.evidences.filter((e) => e.source_ref?.split('#')[0] === name);
        const isMissing = missing.has(name);
        return (
          <div key={`${path}-${i}`} className="attach">
            {isMissing ? (
              <div className="attach-img small muted">File not found</div>
            ) : isImage ? (
              <div className="attach-img">
                <img src={api.attachmentUrl(claim.claim_id, i)} alt={`Attachment ${name}`} />
              </div>
            ) : isText ? (
              <TextPreview url={api.attachmentUrl(claim.claim_id, i)} />
            ) : (
              <div className="attach-img small muted">No preview for this file type</div>
            )}
            <div className="attach-meta">
              <div className="mono" style={{ fontSize: 12 }}>{name}</div>
              <div className="row" style={{ gap: 4, marginTop: 6 }}>
                {evidence.length === 0 ? (
                  <span className="small muted">No evidence extracted from this file</span>
                ) : (
                  evidence.map((e) => <EvidenceChip key={e.evidence_id} id={e.evidence_id} onClick={onEvidence} />)
                )}
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
}

function TextPreview({ url }: { url: string }) {
  const [text, setText] = useState<string>();
  useEffect(() => {
    let live = true;
    fetch(url)
      .then((r) => (r.ok ? r.text() : Promise.reject(new Error(String(r.status)))))
      .then((t) => live && setText(t))
      .catch(() => live && setText('Preview unavailable.'));
    return () => {
      live = false;
    };
  }, [url]);
  return <pre className="attach-text">{text ?? 'Loading…'}</pre>;
}

function LetterTab({ claim }: { claim: ProcessedClaim }) {
  if (!claim.decision.letter_draft) return <Empty title="No letter drafted" />;
  return (
    <div>
      <div className="notice info" style={{ margin: 16 }}>
        Generated from a fixed template, so it can only state what the decision says.
        {claim.decision.trace?.llm_used ? ' A language model reworded it.' : ' No language model was used.'}
      </div>
      <div className="letter">{claim.decision.letter_draft}</div>
    </div>
  );
}

function RawTab({ claim }: { claim: ProcessedClaim }) {
  const json = JSON.stringify(claim.evidence_store, null, 2);
  const [copied, setCopied] = useState(false);
  return (
    <div>
      <div className="card-pad row" style={{ justifyContent: 'space-between' }}>
        <span className="small muted">
          Exactly what the arbiter receives. Validated against <code>contracts/evidence-store.schema.json</code>:{' '}
          <b>{claim.schema_validation?.valid === false ? 'invalid' : 'valid'}</b>.
        </span>
        <button
          className="btn small"
          onClick={() => {
            void navigator.clipboard?.writeText(json).then(() => {
              setCopied(true);
              window.setTimeout(() => setCopied(false), 1500);
            });
          }}
        >
          {copied ? 'Copied' : 'Copy JSON'}
        </button>
      </div>
      <pre className="json">{json}</pre>
    </div>
  );
}
