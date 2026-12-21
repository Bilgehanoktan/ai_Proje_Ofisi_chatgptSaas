"use client";
import type {ReactNode} from 'react';

function renderInlineBold(text: string): ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((part, idx) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return <strong key={idx}>{part.slice(2, -2)}</strong>;
    }
    return <span key={idx}>{part}</span>;
  });
}

/** Safe, zero-dependency markdown-lite renderer (bold, headings, bullets) using React elements only. */
export default function FormattedReport({
  text,
  className,
  testId,
}: {
  text: string;
  className?: string;
  testId?: string;
}) {
  const lines = text.split(/\r?\n/);
  const blocks: ReactNode[] = [];
  let listItems: ReactNode[] = [];

  function flushList(keyBase: string) {
    if (listItems.length > 0) {
      blocks.push(
        <ul key={`ul-${keyBase}`} style={{margin: '4px 0 8px', paddingLeft: '20px', display: 'grid', gap: '4px'}}>
          {listItems}
        </ul>
      );
      listItems = [];
    }
  }

  lines.forEach((raw, i) => {
    const line = raw.trim();
    if (!line) {
      flushList(String(i));
      return;
    }
    const bulletMatch = line.match(/^[-*•]\s+(.*)$/);
    if (bulletMatch) {
      listItems.push(<li key={`li-${i}`}>{renderInlineBold(bulletMatch[1])}</li>);
      return;
    }
    flushList(String(i));
    const headingMatch = line.match(/^#{1,3}\s+(.*)$/);
    if (headingMatch) {
      blocks.push(
        <h4 key={`h-${i}`} style={{margin: '8px 0 2px', fontSize: '0.95rem', fontWeight: 700}}>
          {renderInlineBold(headingMatch[1])}
        </h4>
      );
      return;
    }
    const numberedMatch = line.match(/^(\d+\.)\s+(.*)$/);
    if (numberedMatch) {
      blocks.push(
        <p key={`n-${i}`} style={{margin: '4px 0'}}>
          <strong style={{color: '#b6a6ff'}}>{numberedMatch[1]}</strong> {renderInlineBold(numberedMatch[2])}
        </p>
      );
      return;
    }
    blocks.push(
      <p key={`p-${i}`} style={{margin: '4px 0'}}>
        {renderInlineBold(line)}
      </p>
    );
  });

  flushList('end');

  return (
    <div className={className} data-testid={testId}>
      {blocks}
    </div>
  );
}
