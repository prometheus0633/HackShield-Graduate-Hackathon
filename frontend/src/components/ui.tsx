import type { ReactNode } from 'react';
import type { Decision, FraudRisk, Route } from '../api/types';
import { decisionLabel, num, riskLabel, routeLabel } from '../lib/format';
import { Icon, type IconName } from './Icon';

const decisionTone: Record<Decision, string> = { covered: 'green', not_covered: 'grey', undetermined: 'amber' };
const routeTone: Record<Route, string> = { automatic: 'blue', human_review: 'amber', fraud_review: 'red' };
const riskTone: Record<FraudRisk, string> = { low: 'green', medium: 'amber', high: 'red', unknown: 'grey' };

export function DecisionBadge({ value, large }: { value: Decision; large?: boolean }) {
  return <span className={`badge ${decisionTone[value] ?? 'grey'}${large ? ' lg' : ''}`}>{decisionLabel[value] ?? value}</span>;
}

export function RouteBadge({ value, large }: { value: Route; large?: boolean }) {
  return <span className={`badge ${routeTone[value] ?? 'grey'}${large ? ' lg' : ''}`}>{routeLabel[value] ?? value}</span>;
}

export function RiskBadge({ value, score }: { value: FraudRisk; score?: number }) {
  return (
    <span className={`badge ${riskTone[value] ?? 'grey'}`}>
      {riskLabel[value] ?? value}
      {score !== undefined && value !== 'unknown' ? <span style={{ fontWeight: 500, opacity: 0.8 }}>· {num(score, 2)}</span> : null}
    </span>
  );
}

export function Card({ title, hint, actions, children, pad }: { title?: ReactNode; hint?: ReactNode; actions?: ReactNode; children: ReactNode; pad?: boolean }) {
  return (
    <section className="card">
      {(title || actions) && (
        <div className="card-head">
          <div>
            {title && <h2>{title}</h2>}
            {hint && <div className="hint">{hint}</div>}
          </div>
          {actions && <div className="row">{actions}</div>}
        </div>
      )}
      <div className={pad ? 'card-pad' : undefined}>{children}</div>
    </section>
  );
}

export function Stat({ label, value, note, good, icon, tone }: { label: string; value: ReactNode; note?: ReactNode; good?: boolean; icon?: IconName; tone?: 'green' | 'purple' | 'amber' }) {
  return (
    <div className="stat">
      {icon && (
        <div className={`stat-icon${tone && tone !== 'green' ? ` ${tone}` : ''}`}>
          <Icon name={icon} size={30} strokeWidth={1.6} />
        </div>
      )}
      <div style={{ minWidth: 0 }}>
        <div className="stat-label">{label}</div>
        <div className={`stat-value${good ? ' good' : ''}`}>{value}</div>
        {note && <div className="stat-note">{note}</div>}
      </div>
    </div>
  );
}

/** One card holding several metrics side by side, split by thin rules. */
export function StatStrip({ children }: { children: ReactNode }) {
  return <section className="card stat-strip">{children}</section>;
}

export function Loading({ label = 'Loading…' }: { label?: string }) {
  return (
    <div className="loading">
      <span className="spinner" /> {label}
    </div>
  );
}

export function ErrorNotice({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="notice error" role="alert">
      <div style={{ flex: 1 }}>{message}</div>
      {onRetry && (
        <button className="btn small" onClick={onRetry}>
          Retry
        </button>
      )}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="empty">
      <h3>{title}</h3>
      {children}
    </div>
  );
}

export function Meter({ value, color }: { value: number; color?: string }) {
  const width = Math.max(0, Math.min(1, value)) * 100;
  return (
    <div className="bar" aria-hidden>
      <span style={{ width: `${width}%`, background: color }} />
    </div>
  );
}

/** Fraud score on a 0–1 track banded by the routing thresholds (0.35 medium, 0.65 high). */
export function FraudGauge({ score, assessable = true }: { score: number; assessable?: boolean }) {
  if (!assessable) {
    return <div className="small muted">Not assessable: required evidence is missing, so no fraud judgement is made (clause C-03).</div>;
  }
  return (
    <div>
      <div className="gauge-track" role="img" aria-label={`Fraud score ${num(score, 3)} on a scale of 0 to 1`}>
        <div className="gauge-marker" style={{ left: `${Math.min(1, Math.max(0, score)) * 100}%` }} />
      </div>
      <div className="gauge-scale">
        <span>0</span>
        <span>medium 0.35</span>
        <span>high 0.65</span>
        <span>1</span>
      </div>
    </div>
  );
}

export function Spinner() {
  return <span className="spinner" />;
}
