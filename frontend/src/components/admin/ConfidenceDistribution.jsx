import React from 'react';

export const ConfidenceDistribution = ({ buckets }) => {
  if (!buckets || buckets.every((b) => b.count === 0)) {
    return (
      <p className="admin-muted" role="status">
        No confidence distribution data yet.
      </p>
    );
  }

  const total = buckets.reduce((sum, b) => sum + b.count, 0) || 1;
  const summaryText = buckets.map((b) => `${b.label}: ${b.count}`).join('; ');

  return (
    <div role="img" aria-label={`Confidence distribution. ${summaryText}`}>
      <p className="sr-only">{summaryText}</p>
      <ul className="admin-confidence-list">
        {buckets.map((bucket) => {
          const pct = Math.round((bucket.count / total) * 100);
          return (
            <li key={bucket.label} className="admin-confidence-row">
              <div className="admin-confidence-meta">
                <span>{bucket.label}</span>
                <span>
                  {bucket.count} ({pct}%)
                </span>
              </div>
              <div className="admin-confidence-track" aria-hidden="true">
                <div
                  className="admin-confidence-fill"
                  style={{
                    width: `${pct}%`,
                    minWidth: bucket.count > 0 ? '4px' : 0,
                  }}
                />
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
};
