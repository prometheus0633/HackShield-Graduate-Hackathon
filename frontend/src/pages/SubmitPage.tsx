import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api } from '../api/client';
import type { ClaimSubmission, SyntheticCase } from '../api/types';
import { Card, ErrorNotice, Loading, Spinner } from '../components/ui';
import { usePortal } from '../components/Layout';
import { errorMessage, eur } from '../lib/format';
import { useAsync } from '../lib/useAsync';

interface FormState {
  claimId: string;
  policyId: string;
  date: string;
  type: string;
  description: string;
  amount: string;
  attachments: string[];
}

const INCIDENT_TYPES = [
  { value: 'collision', label: 'Collision' },
  { value: 'mechanical_failure', label: 'Mechanical failure' },
  { value: 'theft', label: 'Theft' },
  { value: 'glass', label: 'Glass breakage' },
  { value: '', label: 'Not stated (inferred from description)' },
];

/** Starting points built on CLM-SYN-001, each changing one thing. Outcomes measured on this backend. */
const SCENARIOS: { key: string; title: string; change: string; outcome: string; apply: (f: FormState) => FormState }[] = [
  {
    key: 'baseline',
    title: 'Clean collision',
    change: 'CLM-SYN-001 as supplied: photo and repair estimate agree.',
    outcome: 'Covered automatically, €1,550 after deductible',
    apply: (f) => f,
  },
  {
    key: 'no-estimate',
    title: 'Repair estimate missing',
    change: 'Same claim without the repair estimate.',
    outcome: 'Human review, fraud risk unknown (C-03)',
    apply: (f) => ({ ...f, attachments: f.attachments.filter((a) => !a.endsWith('repair-estimate.txt')) }),
  },
  {
    key: 'inflated',
    title: 'Inflated amount',
    change: 'Declares €9,800 while the garage estimate says €1,850.',
    outcome: 'Fraud review, high risk',
    apply: (f) => ({ ...f, amount: '9800' }),
  },
  {
    key: 'breakdown',
    title: 'Engine breakdown',
    change: 'Mechanical failure instead of a collision.',
    outcome: 'Not covered: excluded by clause C-02',
    apply: (f) => ({ ...f, type: 'mechanical_failure', description: 'Engine failure on the motorway.' }),
  },
  {
    key: 'before-policy',
    title: 'Before the policy started',
    change: 'Policy POL-SYN-AUTO-003 starts on 1 June; incident on 15 March.',
    outcome: 'Not covered: outside the policy period',
    apply: (f) => ({ ...f, policyId: 'POL-SYN-AUTO-003', date: '2026-03-15' }),
  },
  {
    key: 'liability',
    title: 'Third-party cover only',
    change: 'Policy POL-SYN-AUTO-004 covers third-party liability only.',
    outcome: 'Not covered: no collision guarantee',
    apply: (f) => ({ ...f, policyId: 'POL-SYN-AUTO-004' }),
  },
  {
    key: 'no-attachments',
    title: 'No documents at all',
    change: 'A declaration with no photo and no estimate.',
    outcome: 'Human review, fraud risk unknown',
    apply: (f) => ({ ...f, attachments: [] }),
  },
];

function fromCase(c: SyntheticCase): FormState {
  const s = c.claim;
  return {
    claimId: '',
    policyId: s.policy_id ?? '',
    date: s.incident?.date ?? '',
    type: s.incident?.type ?? '',
    description: s.incident?.description ?? '',
    amount: String(s.estimated_amount_eur ?? s.incident?.estimated_amount_eur ?? ''),
    attachments: (s.attachments ?? []).map((a) => (typeof a === 'string' ? a : a.path ?? '')).filter(Boolean),
  };
}

function freshId(prefix: string): string {
  const t = new Date();
  const stamp = `${t.getHours()}`.padStart(2, '0') + `${t.getMinutes()}`.padStart(2, '0') + `${t.getSeconds()}`.padStart(2, '0');
  return `${prefix}-${stamp}`;
}

const EMPTY: FormState = { claimId: '', policyId: '', date: '', type: 'collision', description: '', amount: '', attachments: [] };

export function SubmitPage() {
  const policies = useAsync(() => api.policies());
  const cases = useAsync(() => api.cases());
  const options = useAsync(() => api.attachmentOptions());
  const [form, setForm] = useState<FormState>(EMPTY);
  const [source, setSource] = useState<string>();
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string>();
  const navigate = useNavigate();
  const { refreshQueue } = usePortal();

  const base = useMemo(() => cases.data?.find((c) => c.claim.claim_id === 'CLM-SYN-001'), [cases.data]);

  useEffect(() => {
    if (base && !source) {
      setForm({ ...fromCase(base), claimId: freshId('CLM-WHATIF') });
      setSource('scenario:baseline');
    }
  }, [base, source]);

  const loadScenario = (key: string) => {
    if (!base) return;
    const scenario = SCENARIOS.find((s) => s.key === key)!;
    setForm({ ...scenario.apply(fromCase(base)), claimId: freshId('CLM-WHATIF') });
    setSource(`scenario:${key}`);
    setError(undefined);
  };

  const loadCase = (c: SyntheticCase) => {
    setForm({ ...fromCase(c), claimId: freshId(`${c.claim.claim_id}-COPY`) });
    setSource(`case:${c.claim.claim_id}`);
    setError(undefined);
  };

  const update = <K extends keyof FormState>(key: K, value: FormState[K]) => setForm((f) => ({ ...f, [key]: value }));

  const toggleAttachment = (path: string) =>
    setForm((f) => ({ ...f, attachments: f.attachments.includes(path) ? f.attachments.filter((p) => p !== path) : [...f.attachments, path] }));

  const policy = policies.data?.find((p) => p.policy_id === form.policyId);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setSubmitting(true);
    setError(undefined);
    const amount = form.amount.trim() === '' ? undefined : Number(form.amount);
    const claim: ClaimSubmission = {
      claim_id: form.claimId.trim() || freshId('CLM-WHATIF'),
      domain: 'auto',
      policy_id: form.policyId || undefined,
      declared_at: new Date().toISOString(),
      incident: {
        date: form.date || undefined,
        type: form.type || undefined,
        description: form.description || undefined,
      },
      estimated_amount_eur: amount !== undefined && Number.isFinite(amount) ? Math.round(amount) : undefined,
      attachments: form.attachments,
      reported_by: 'policyholder',
    };
    try {
      const processed = await api.submit(claim);
      refreshQueue();
      navigate(`/claims/${processed.claim_id}`);
    } catch (e) {
      setError(errorMessage(e));
      setSubmitting(false);
    }
  };

  const loadError = policies.error ?? cases.error ?? options.error;
  if (loadError) {
    return (
      <div className="page">
        <ErrorNotice message={loadError} onRetry={() => { void policies.reload(); void cases.reload(); void options.reload(); }} />
      </div>
    );
  }
  if (!policies.data || !cases.data || !options.data) return <div className="page"><Loading /></div>;

  const activeScenario = source?.startsWith('scenario:') ? source.slice('scenario:'.length) : undefined;

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>New claim</h1>
          <p className="sub">
            Submit a claim and watch the pipeline decide. Start from a scenario to see how one change moves the decision,
            or edit any field yourself. Files come from the organisers' demo folder.
          </p>
        </div>
      </div>

      <div className="grid-main">
        <form className="card" onSubmit={submit}>
          <div className="card-head">
            <h2>Claim file</h2>
            <span className="hint">{source?.startsWith('case:') ? `Copied from ${source.slice(5)}` : activeScenario ? `Scenario: ${SCENARIOS.find((s) => s.key === activeScenario)?.title}` : ''}</span>
          </div>
          <div className="card-pad form-grid">
            <div className="field">
              <label htmlFor="claimId">Claim id</label>
              <input id="claimId" className="input mono" value={form.claimId} onChange={(e) => update('claimId', e.target.value)} />
              <span className="help">Reusing an id replaces that claim.</span>
            </div>
            <div className="field">
              <label htmlFor="policy">Policy</label>
              <select id="policy" className="select" value={form.policyId} onChange={(e) => update('policyId', e.target.value)}>
                <option value="">No policy</option>
                {policies.data.map((p) => (
                  <option key={p.policy_id} value={p.policy_id}>
                    {p.policy_id} · {p.product}
                  </option>
                ))}
              </select>
              <span className="help">
                {policy
                  ? `Covers ${policy.coverage.join(', ').replace(/_/g, ' ')} · ${policy.effective_from} to ${policy.effective_to} · deductible ${eur(policy.deductible_eur)}`
                  : 'Without a policy the claim cannot be covered.'}
              </span>
            </div>
            <div className="field">
              <label htmlFor="date">Incident date</label>
              <input id="date" type="date" className="input" value={form.date} onChange={(e) => update('date', e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="type">Incident type</label>
              <select id="type" className="select" value={form.type} onChange={(e) => update('type', e.target.value)}>
                {INCIDENT_TYPES.map((t) => (
                  <option key={t.value} value={t.value}>
                    {t.label}
                  </option>
                ))}
              </select>
            </div>
            <div className="field full">
              <label htmlFor="description">What happened</label>
              <textarea id="description" className="textarea" value={form.description} onChange={(e) => update('description', e.target.value)} />
              <span className="help">Words such as “alleged” or “overnight” are read as an unwitnessed event, a weak fraud signal.</span>
            </div>
            <div className="field">
              <label htmlFor="amount">Declared amount (EUR)</label>
              <input id="amount" type="number" min={0} className="input" value={form.amount} onChange={(e) => update('amount', e.target.value)} />
            </div>
            <div />
            <div className="field full">
              <label>Attachments</label>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                {options.data.map((o) => (
                  <label key={o.path} className="check">
                    <input type="checkbox" checked={form.attachments.includes(o.path)} onChange={() => toggleAttachment(o.path)} />
                    <span style={{ flex: 1 }}>
                      <span className="mono" style={{ fontSize: 12 }}>{o.file_name}</span>
                    </span>
                    <span className="badge plain grey">{o.modality === 'pdf' ? 'document' : o.modality}</span>
                  </label>
                ))}
              </div>
            </div>
          </div>
          <div className="card-pad row" style={{ borderTop: '1px solid var(--line-2)', justifyContent: 'flex-end' }}>
            {error && <div style={{ flex: 1 }}><ErrorNotice message={error} /></div>}
            <Link to="/claims" className="btn">
              Cancel
            </Link>
            <button type="submit" className="btn primary" disabled={submitting}>
              {submitting ? <Spinner /> : null} Submit and decide
            </button>
          </div>
        </form>

        <div className="stack">
          <Card title="Scenarios" hint="Each changes one thing in CLM-SYN-001">
            <div>
              {SCENARIOS.map((s) => (
                <button
                  key={s.key}
                  type="button"
                  onClick={() => loadScenario(s.key)}
                  className="scenario"
                  style={{
                    display: 'block',
                    width: '100%',
                    textAlign: 'left',
                    padding: '11px 16px',
                    border: 'none',
                    borderBottom: '1px solid var(--line-2)',
                    background: activeScenario === s.key ? 'var(--navy-50)' : 'transparent',
                    cursor: 'pointer',
                    font: 'inherit',
                  }}
                >
                  <div style={{ fontWeight: 600 }}>{s.title}</div>
                  <div className="small muted">{s.change}</div>
                  <div className="small" style={{ color: 'var(--navy)', marginTop: 2 }}>→ {s.outcome}</div>
                </button>
              ))}
            </div>
          </Card>
          <Card title="Or copy a test case">
            <div className="card-pad row" style={{ gap: 6 }}>
              {cases.data.map((c) => (
                <button key={c.claim.claim_id} type="button" className="btn small" onClick={() => loadCase(c)}>
                  {c.claim.claim_id}
                </button>
              ))}
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}
