import { Fragment } from 'react';

const TOKEN = /(ev-[a-z0-9]+(?:-[a-z0-9]+)*|C-0[1-9])/g;

/**
 * Renders backend text with every evidence id and clause id turned into a clickable chip,
 * so a reader can jump from any statement to the evidence behind it.
 */
export function CitedText({
  text,
  known,
  onEvidence,
  onClause,
}: {
  text: string;
  known?: Set<string>;
  onEvidence?: (id: string) => void;
  onClause?: (id: string) => void;
}) {
  const parts = text.split(TOKEN);
  return (
    <>
      {parts.map((part, i) => {
        if (i % 2 === 0) return <Fragment key={i}>{part}</Fragment>;
        if (part.startsWith('C-')) {
          return (
            <button key={i} type="button" className="chip chip-clause" onClick={() => onClause?.(part)} title="Show this clause">
              {part}
            </button>
          );
        }
        const missing = known && !known.has(part);
        return (
          <button
            key={i}
            type="button"
            className={`chip${missing ? ' missing' : ''}`}
            onClick={() => !missing && onEvidence?.(part)}
            title={missing ? 'Not in the evidence store' : 'Show this evidence'}
          >
            {part}
          </button>
        );
      })}
    </>
  );
}

export function EvidenceChip({ id, onClick, missing }: { id: string; onClick?: (id: string) => void; missing?: boolean }) {
  const isClause = /^C-\d+$/.test(id);
  return (
    <button
      type="button"
      className={`chip${isClause ? ' chip-clause' : ''}${missing ? ' missing' : ''}`}
      onClick={() => !missing && onClick?.(id)}
      title={missing ? 'Not in the evidence store' : isClause ? 'Show this clause' : 'Show this evidence'}
    >
      {id}
    </button>
  );
}
