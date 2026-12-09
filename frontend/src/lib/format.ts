import type { Decision, FraudRisk, Route, SourceType } from '../api/types';

export const decisionLabel: Record<Decision, string> = {
  covered: 'Covered',
  not_covered: 'Not covered',
  undetermined: 'Undetermined',
};

export const routeLabel: Record<Route, string> = {
  automatic: 'Automatic',
  human_review: 'Human review',
  fraud_review: 'Fraud review',
};

export const riskLabel: Record<FraudRisk, string> = {
  low: 'Low',
  medium: 'Medium',
  high: 'High',
  unknown: 'Unknown',
};

export const modalityLabel: Record<SourceType, string> = {
  form: 'Declaration form',
  pdf: 'Repair estimate / documents',
  image: 'Damage images',
  contract: 'Policy',
  audio: 'Audio',
};

export const modalityOrder: SourceType[] = ['form', 'pdf', 'image', 'contract', 'audio'];

export function eur(value: number | undefined | null): string {
  if (value === undefined || value === null) return '—';
  return new Intl.NumberFormat('en-GB', { style: 'currency', currency: 'EUR', maximumFractionDigits: 0 }).format(value);
}

export function pct(value: number | undefined | null, digits = 0): string {
  if (value === undefined || value === null || Number.isNaN(value)) return '—';
  return `${(value * 100).toFixed(digits)}%`;
}

export function num(value: number | undefined | null, digits = 2): string {
  if (value === undefined || value === null || Number.isNaN(value)) return '—';
  return value.toFixed(digits);
}

export function ms(value: number | undefined | null): string {
  if (value === undefined || value === null) return '—';
  return `${Number.isInteger(value) ? value : value.toFixed(1)} ms`;
}

/** Friendly name for a pipeline step id, numbered as in ClaimOrchestrator. */
export function stepLabel(step: string): { n: string; name: string } {
  const agents: Record<string, string> = {
    'form-agent': 'FormAgent',
    'document-agent': 'DocumentAgent',
    'image-agent': 'ImageAgent',
    'policy-agent': 'PolicyAgent',
  };
  if (step.startsWith('agent:')) {
    const id = step.slice('agent:'.length);
    return { n: '3', name: `${agents[id] ?? id} — specialist agent` };
  }
  const steps: Record<string, [string, string]> = {
    'intake-validation': ['1', 'Intake validation'],
    classification: ['2', 'Classification and policy lookup'],
    'evidence-store': ['4', 'Evidence store assembled and schema-checked'],
    'consistency-audit': ['5', 'Consistency audit'],
    'fraud-aggregation': ['6', 'Fraud scoring'],
    'contract-reasoning': ['7', 'Contract reasoning'],
    'blind-arbitration': ['8', 'Blind arbitration and citation check'],
    degradation: ['9', 'Degradation check'],
    'letter-generation': ['10', 'Customer letter'],
  };
  const known = steps[step];
  return known ? { n: known[0], name: known[1] } : { n: '·', name: step };
}

export function humanize(key: string): string {
  return key.replace(/_/g, ' ');
}

export function formatValue(value: unknown): string {
  if (value === null || value === undefined) return '—';
  if (Array.isArray(value)) return value.length === 0 ? 'none' : value.map(formatValue).join(', ');
  if (typeof value === 'boolean') return value ? 'yes' : 'no';
  if (typeof value === 'number') return Number.isInteger(value) ? String(value) : value.toFixed(4).replace(/0+$/, '').replace(/\.$/, '');
  if (typeof value === 'object') return JSON.stringify(value);
  return String(value);
}

export function errorMessage(e: unknown): string {
  return e instanceof Error ? e.message : String(e);
}
