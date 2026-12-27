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
        <ul key={`ul-${keyBase}`} className="formatted-report-list">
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
        <h4 key={`h-${i}`} className="formatted-report-heading">
          {renderInlineBold(headingMatch[1])}
        </h4>
      );
      return;
    }
    const numberedMatch = line.match(/^(\d+\.)\s+(.*)$/);
    if (numberedMatch) {
      blocks.push(
        <p key={`n-${i}`} className="formatted-report-step">
          <span className="formatted-report-num">{numberedMatch[1]}</span>{' '}
          {renderInlineBold(numberedMatch[2])}
        </p>
      );
      return;
    }
    blocks.push(
      <p key={`p-${i}`} className="formatted-report-p">
        {renderInlineBold(line)}
      </p>
    );
  });

  flushList('end');

  return (
    <div className={className ? `formatted-report ${className}` : 'formatted-report'} data-testid={testId}>
      {blocks}
    </div>
  );
}
