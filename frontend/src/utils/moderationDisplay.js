export const isConfidenceAvailable = (prediction, languageSupported = true) => {
  if (languageSupported === false) return false;
  if (!prediction) return false;
  if (prediction.confidence_available === false) return false;
  if (prediction.is_fallback) return false;
  if (
    prediction.prediction_source === 'unsupported_language'
    || prediction.prediction_source === 'heuristic_fallback'
  ) {
    return false;
  }
  return typeof prediction.confidence === 'number' && Number.isFinite(prediction.confidence);
};

export const formatConfidenceDisplay = (
  prediction,
  { languageSupported = true, includeLevel = false } = {},
) => {
  if (!prediction) return '—';
  if (!isConfidenceAvailable(prediction, languageSupported)) {
    return languageSupported === false || prediction.prediction_source === 'unsupported_language'
      ? 'Unavailable (unsupported language)'
      : 'Unavailable';
  }
  const base = `${Math.round(Math.max(0, Math.min(1, prediction.confidence)) * 100)}%`;
  return includeLevel && prediction.confidence_level
    ? `${base} · ${prediction.confidence_level.toLowerCase()}`
    : base;
};

export const formatHistoryConfidence = (row) => {
  if (!row || row.confidence == null) return '—';
  if (row.ai_label === 'Uncertain' && Number(row.confidence) === 0) {
    return 'Unavailable';
  }
  return `${Math.round(Number(row.confidence) * 100)}%`;
};

const STALE_PENDING_MARKERS = [
  'pending human review',
  'pending review',
  'awaiting human review',
  'awaiting review',
  'flagged for human review',
  'human review before publishing',
  'not published until reviewed',
  'requires human review',
  'held for manual review',
  'provisional',
];

export const isStalePendingExplanation = (text) => {
  if (!text || typeof text !== 'string') return false;
  const normalized = text.trim().toLowerCase();
  if (!normalized) return false;
  return STALE_PENDING_MARKERS.some((marker) => normalized.includes(marker));
};

export const formatHumanDecisionAction = (humanRecord) => {
  const raw = humanRecord?.decision || humanRecord?.review_action;
  if (!raw) return 'Not reviewed';
  const upper = String(raw).toUpperCase();
  if (upper === 'BLOCKED' || upper === 'REJECT') return 'Rejected & blocked';
  if (upper === 'APPROVED') return 'Approved & published';
  if (upper === 'FLAGGED_FOR_REVIEW' || upper === 'FLAG') return 'Flagged for secondary review';
  return raw;
};

export const getUserModerationSummary = (item) => {
  const status = item?.moderation_status || 'APPROVED';
  const humanRecord = item?.human_decision || item?.human_review || null;
  const storedReason = (
    item?.rejection_reason
    || humanRecord?.rejection_reason
    || ''
  ).trim();
  const rawExplanation = (item?.moderation_explanation || '').trim();
  const safeExplanation = rawExplanation && !isStalePendingExplanation(rawExplanation)
    ? rawExplanation
    : '';
  const appealPending = status === 'FLAGGED_FOR_REVIEW' && Boolean(
    item?.appeal_requested_at
    || humanRecord?.decision === 'BLOCKED',
  );

  if (status === 'BLOCKED') {
    if (storedReason) {
      return {
        status,
        appealPending: false,
        canSubmitAppeal: true,
        statusLabel: 'Rejected and not published',
        headline: 'Rejected by human moderation (not published)',
        rejectionReason: storedReason,
        isLegacyWithoutReason: false,
        detail: `Rejection reason: ${storedReason}`,
        reviewedAt: humanRecord?.reviewed_at || null,
        appealRequestedAt: item?.appeal_requested_at || null,
        humanActionLabel: formatHumanDecisionAction(humanRecord || { decision: 'BLOCKED' }),
      };
    }
    return {
      status,
      appealPending: false,
      canSubmitAppeal: true,
      statusLabel: 'Rejected and not published',
      headline: 'Rejected by moderation (not published)',
      rejectionReason: null,
      isLegacyWithoutReason: true,
      detail: 'No rejection reason was recorded for this earlier moderation decision.',
      reviewedAt: humanRecord?.reviewed_at || null,
      appealRequestedAt: item?.appeal_requested_at || null,
      humanActionLabel: formatHumanDecisionAction(humanRecord || { decision: 'BLOCKED' }),
    };
  }

  if (status === 'APPROVED') {
    const humanApproved = humanRecord?.decision === 'APPROVED' || item?.admin_reviewed === true;
    return {
      status,
      appealPending: false,
      canSubmitAppeal: false,
      statusLabel: humanApproved ? 'Approved by moderator and published' : 'Published',
      headline: humanApproved ? 'Approved by human moderation and published' : 'Published',
      rejectionReason: null,
      isLegacyWithoutReason: false,
      detail: safeExplanation || (
        humanApproved
          ? 'Approved by a human moderator and visible to readers.'
          : 'Published.'
      ),
      reviewedAt: humanRecord?.reviewed_at || null,
      appealRequestedAt: item?.appeal_requested_at || null,
      humanActionLabel: humanRecord ? formatHumanDecisionAction(humanRecord) : null,
    };
  }

  if (appealPending) {
    return {
      status: 'FLAGGED_FOR_REVIEW',
      appealPending: true,
      canSubmitAppeal: false,
      statusLabel: 'Appeal pending human review',
      headline: 'Appeal pending human review',
      rejectionReason: storedReason || null,
      isLegacyWithoutReason: !storedReason,
      detail: 'Your appeal has been submitted and is waiting for a human moderator decision.',
      reviewedAt: humanRecord?.reviewed_at || null,
      appealRequestedAt: item?.appeal_requested_at || null,
      humanActionLabel: humanRecord ? `Prior decision: ${formatHumanDecisionAction(humanRecord)}` : 'Appeal pending',
    };
  }

  return {
    status: 'FLAGGED_FOR_REVIEW',
    appealPending: false,
    canSubmitAppeal: false,
    statusLabel: 'Pending initial human review',
    headline: 'Pending initial human review',
    rejectionReason: null,
    isLegacyWithoutReason: false,
    detail: 'This content is pending human review and is not published to public feeds yet.',
    reviewedAt: humanRecord?.reviewed_at || null,
    appealRequestedAt: null,
    humanActionLabel: humanRecord ? formatHumanDecisionAction(humanRecord) : 'Awaiting moderator decision',
  };
};

export const getPostActionVisibility = (post, { isOwner = false, hasExplanationDetails = false } = {}) => {
  if (!isOwner || !post) {
    return {
      showReviewDetails: false,
      showSubmitAppeal: false,
      showAppealPendingStatus: false,
    };
  }
  const summary = getUserModerationSummary(post);
  const showReviewDetails = Boolean(
    hasExplanationDetails
    || summary.status !== 'APPROVED'
    || post.human_decision
    || summary.appealPending,
  );
  return {
    showReviewDetails,
    showSubmitAppeal: summary.status === 'BLOCKED' && summary.canSubmitAppeal,
    showAppealPendingStatus: summary.appealPending,
  };
};
