import React from 'react';

export const AnalyticsCards = ({ analytics }) => {
  if (!analytics) return null;

  const evalData = analytics.model_evaluation || {};
  const metrics = evalData.metrics;
  const hasEval = Boolean(metrics && evalData.evaluation_status === 'COMPLETED');

  return (
    <div>
      <div
        className="admin-metric-grid"
        role="group"
        aria-label="Moderation statistics from database"
      >
        <MetricCard label="Total moderation items" value={analytics.total_moderation_items} />
        <MetricCard label="Posts" value={analytics.total_posts} />
        <MetricCard label="Comments" value={analytics.total_comments} />
        <MetricCard label="Approved" value={analytics.approved_count} toneClass="admin-tone-normal" />
        <MetricCard label="Flagged" value={analytics.flagged_count} toneClass="admin-tone-flagged" />
        <MetricCard label="Pending manual review" value={analytics.pending_manual_reviews ?? analytics.flagged_count} toneClass="admin-tone-flagged" />
        <MetricCard label="Blocked" value={analytics.blocked_count} toneClass="admin-tone-danger" />
        <MetricCard label="Admin overrides" value={analytics.override_count} />
      </div>

      <div className="card">
        <h2 className="admin-section-title">Classification summary</h2>
        <div className="admin-metric-grid admin-metric-grid-compact" style={{ marginBottom: 0 }}>
          <MetricCard label="Hate speech" value={analytics.hate_speech_count} toneClass="admin-tone-danger" />
          <MetricCard label="Offensive" value={analytics.offensive_count} toneClass="admin-tone-warning" />
          <MetricCard label="Normal" value={analytics.normal_count} toneClass="admin-tone-normal" />
        </div>
        <p className="sr-only" role="status">
          Classification counts: hate {analytics.hate_speech_count}, offensive {analytics.offensive_count}, normal {analytics.normal_count}.
        </p>
      </div>

      <div className="card admin-model-card">
        <h2 className="admin-section-title">Model performance</h2>

        {hasEval ? (
          <div>
            <div className="admin-metric-grid admin-metric-grid-compact">
              <MetricCard label="Accuracy" value={`${Math.round(metrics.accuracy * 100)}%`} toneClass="admin-tone-normal" />
              <MetricCard label="Precision (macro)" value={`${Math.round(metrics.macro_precision * 100)}%`} toneClass="admin-tone-blue" />
              <MetricCard label="Recall (macro)" value={`${Math.round(metrics.macro_recall * 100)}%`} toneClass="admin-tone-flagged" />
              <MetricCard label="F1 (macro)" value={`${Math.round(metrics.macro_f1_score * 100)}%`} toneClass="admin-tone-warning" />
            </div>

            {evalData.confusion_matrix && (
              <div>
                <h3 className="admin-subheading">Confusion matrix</h3>
                <div className="table-responsive" role="region" aria-label="Model confusion matrix" tabIndex={0}>
                  <table className="table" aria-label="Confusion matrix for model evaluation">
                    <caption className="sr-only">Rows are actual classes, columns are predicted classes.</caption>
                    <thead>
                      <tr>
                        <th scope="col">Actual \ Predicted</th>
                        <th scope="col">Hate speech</th>
                        <th scope="col">Offensive</th>
                        <th scope="col">Normal</th>
                      </tr>
                    </thead>
                    <tbody>
                      {evalData.confusion_matrix.labels.map((rowLabel, rIdx) => (
                        <tr key={rowLabel}>
                          <th scope="row">{rowLabel}</th>
                          {evalData.confusion_matrix.matrix[rIdx].map((val, cIdx) => (
                            <td
                              key={cIdx}
                              className={rIdx === cIdx ? 'admin-cm-match' : 'admin-cm-miss'}
                            >
                              {val}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        ) : (
          <p className="admin-soft-panel" role="status">
            Model evaluation data not available.
          </p>
        )}
      </div>

      <div className="card">
        <h2 className="admin-section-title">Active moderation model</h2>
        <dl className="admin-dl">
          <dt>Inference backend</dt>
          <dd>{analytics.model_information?.inference_backend || 'Unavailable'}</dd>
          <dt>Model name</dt>
          <dd>{analytics.model_information?.model_name || 'Not loaded'}</dd>
          <dt>Model version</dt>
          <dd>{analytics.model_information?.model_version || '—'}</dd>
          <dt>Automatic moderation</dt>
          <dd>
            {analytics.model_information?.auto_moderation_enabled
              ? `Enabled (auto-approved: ${analytics.model_information?.auto_approved_count ?? 0}, auto-blocked: ${analytics.model_information?.auto_blocked_count ?? 0})`
              : 'Disabled (all submissions routed to human review)'}
          </dd>
          {analytics.model_information?.thresholds && (
            <>
              <dt>Auto decision thresholds</dt>
              <dd>
                Normal ≥ {Math.round(analytics.model_information.thresholds.normal_auto_approve * 100)}%
                {' · '}
                Offensive ≥ {Math.round(analytics.model_information.thresholds.offensive_auto_block * 100)}%
                {' · '}
                Hate Speech ≥ {Math.round(analytics.model_information.thresholds.hate_speech_auto_block * 100)}%
              </dd>
            </>
          )}
        </dl>
      </div>
    </div>
  );
};

function MetricCard({ label, value, toneClass = '' }) {
  return (
    <div className="card admin-metric-card">
      <div className="admin-metric-label">{label}</div>
      <div className={`admin-metric-value ${toneClass}`.trim()}>{value}</div>
    </div>
  );
}
