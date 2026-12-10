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
  const automatedRecord = item?.automated_decision || null;
  const appeal = item?.appeal || null;
  const appealResolution = item?.appeal_resolution || null;
  const appealStatus = item?.appeal_status || appeal?.status || appealResolution?.decision || null;
  const isAutomatedDecision = Boolean(
    item?.decision_source === 'AUTOMATIC'
    || (automatedRecord && (automatedRecord.decision === status || !humanRecord)),
  );
  const storedReason = (
    appeal?.original_rejection_reason
    || item?.rejection_reason
    || humanRecord?.rejection_reason
    || automatedRecord?.reason
    || ''
  ).trim();
  const rawExplanation = (item?.moderation_explanation || '').trim();
  const safeExplanation = rawExplanation && !isStalePendingExplanation(rawExplanation)
    ? rawExplanation
    : '';
  const appealReason = (appeal?.appeal_reason || '').trim() || null;
  const appealSubmittedAt = appeal?.submitted_at || item?.appeal_requested_at || null;
  const appealResolutionReason = (
    appeal?.resolution_reason
    || appealResolution?.resolution_reason
    || ''
  ).trim() || null;
  const appealResolvedAt = appeal?.resolved_at || appealResolution?.resolved_at || null;
  const legacyAppealed = status === 'FLAGGED_FOR_REVIEW' && !appealStatus && Boolean(
    item?.appeal_requested_at
    || humanRecord?.decision === 'BLOCKED',
  );
  const appealPending = appealStatus === 'PENDING' || legacyAppealed;

  if (appealPending) {
    return {
      stateKey: 'APPEAL_PENDING',
      status,
      appealStatus: 'PENDING',
      appealPending: true,
      canSubmitAppeal: false,
      isAutomated: false,
      statusLabel: 'Appeal pending human review',
      headline: 'Appeal pending human review',
      rejectionReason: storedReason || null,
      originalRejectionReason: storedReason || null,
      appealReason,
      appealSubmittedAt,
      appealResolutionReason: null,
      appealResolvedAt: null,
      isLegacyWithoutReason: !storedReason,
      isLegacyAppealWithoutReason: !appealReason,
      detail: 'Content remains blocked and unpublished while a moderator reviews your appeal.',
      reviewedAt: humanRecord?.reviewed_at || automatedRecord?.decided_at || null,
      appealRequestedAt: appealSubmittedAt,
      humanActionLabel: humanRecord
        ? `Prior decision: ${formatHumanDecisionAction(humanRecord)}`
        : (isAutomatedDecision ? 'Prior decision: Automatically blocked by AI moderation' : 'Appeal pending'),
    };
  }

  if (status === 'APPROVED' && appealStatus === 'ACCEPTED') {
    return {
      stateKey: 'APPEAL_ACCEPTED',
      status: 'APPROVED',
      appealStatus: 'ACCEPTED',
      appealPending: false,
      canSubmitAppeal: false,
      isAutomated: false,
      statusLabel: 'Appeal accepted and published',
      headline: 'Appeal accepted — published',
      rejectionReason: storedReason || null,
      originalRejectionReason: storedReason || null,
      appealReason,
      appealSubmittedAt,
      appealResolutionReason,
      appealResolvedAt,
      isLegacyWithoutReason: false,
      isLegacyAppealWithoutReason: !appealReason,
      detail: 'A moderator accepted your appeal and published this content.',
      reviewedAt: humanRecord?.reviewed_at || null,
      appealRequestedAt: appealSubmittedAt,
      humanActionLabel: 'Appeal accepted & published',
    };
  }

  if (status === 'BLOCKED' && appealStatus === 'REJECTED') {
    return {
      stateKey: 'APPEAL_REJECTED',
      status: 'BLOCKED',
      appealStatus: 'REJECTED',
      appealPending: false,
      canSubmitAppeal: false,
      isAutomated: false,
      statusLabel: 'Appeal rejected — unpublished',
      headline: 'Appeal rejected — content remains unpublished',
      rejectionReason: storedReason || null,
      originalRejectionReason: storedReason || null,
      appealReason,
      appealSubmittedAt,
      appealResolutionReason,
      appealResolvedAt,
      isLegacyWithoutReason: !storedReason,
      isLegacyAppealWithoutReason: !appealReason,
      detail: 'Your appeal was reviewed and rejected. This moderation decision cannot be appealed again.',
      reviewedAt: humanRecord?.reviewed_at || null,
      appealRequestedAt: appealSubmittedAt,
      humanActionLabel: 'Appeal rejected',
    };
  }

  if (status === 'BLOCKED') {
    const humanBlocked = humanRecord?.decision === 'BLOCKED' || Boolean(item?.admin_reviewed);
    if (isAutomatedDecision && !humanBlocked) {
      return {
        stateKey: 'REJECTED',
        status,
        appealStatus: null,
        appealPending: false,
        canSubmitAppeal: true,
        isAutomated: true,
        statusLabel: 'Automatically blocked (not published)',
        headline: 'Automatically blocked by AI moderation (not published)',
        rejectionReason: storedReason || null,
        originalRejectionReason: storedReason || null,
        appealReason: null,
        appealSubmittedAt: null,
        appealResolutionReason: null,
        appealResolvedAt: null,
        isLegacyWithoutReason: !storedReason,
        isLegacyAppealWithoutReason: false,
        detail: storedReason ? '' : 'Blocked automatically based on high-confidence policy risk signals.',
        reviewedAt: automatedRecord?.decided_at || item?.created_at || null,
        appealRequestedAt: null,
        humanActionLabel: 'Automatically blocked by AI moderation',
      };
    }
    if (storedReason) {
      return {
        stateKey: 'REJECTED',
        status,
        appealStatus: null,
        appealPending: false,
        canSubmitAppeal: true,
        isAutomated: false,
        statusLabel: 'Rejected and not published',
        headline: 'Rejected by human moderation (not published)',
        rejectionReason: storedReason,
        originalRejectionReason: storedReason,
        appealReason: null,
        appealSubmittedAt: null,
        appealResolutionReason: null,
        appealResolvedAt: null,
        isLegacyWithoutReason: false,
        isLegacyAppealWithoutReason: false,
        detail: '',
        reviewedAt: humanRecord?.reviewed_at || null,
        appealRequestedAt: null,
        humanActionLabel: formatHumanDecisionAction(humanRecord || { decision: 'BLOCKED' }),
      };
    }
    return {
      stateKey: 'REJECTED',
      status,
      appealStatus: null,
      appealPending: false,
      canSubmitAppeal: true,
      isAutomated: false,
      statusLabel: 'Rejected and not published',
      headline: 'Rejected by moderation (not published)',
      rejectionReason: null,
      originalRejectionReason: null,
      appealReason: null,
      appealSubmittedAt: null,
      appealResolutionReason: null,
      appealResolvedAt: null,
      isLegacyWithoutReason: true,
      isLegacyAppealWithoutReason: false,
      detail: 'No rejection reason was recorded for this earlier moderation decision.',
      reviewedAt: humanRecord?.reviewed_at || null,
      appealRequestedAt: null,
      humanActionLabel: formatHumanDecisionAction(humanRecord || { decision: 'BLOCKED' }),
    };
  }

  if (status === 'APPROVED') {
    const humanApproved = humanRecord?.decision === 'APPROVED' || item?.admin_reviewed === true;
    const autoApproved = !humanApproved && isAutomatedDecision;
    return {
      stateKey: 'APPROVED',
      status,
      appealStatus: null,
      appealPending: false,
      canSubmitAppeal: false,
      isAutomated: autoApproved,
      statusLabel: humanApproved
        ? 'Approved by moderator and published'
        : autoApproved
          ? 'Automatically approved and published'
          : 'Published',
      headline: humanApproved
        ? 'Approved by human moderation and published'
        : autoApproved
          ? 'Automatically approved and published'
          : 'Published',
      rejectionReason: null,
      originalRejectionReason: null,
      appealReason: null,
      appealSubmittedAt: null,
      appealResolutionReason: null,
      appealResolvedAt: null,
      isLegacyWithoutReason: false,
      isLegacyAppealWithoutReason: false,
      detail: safeExplanation || (
        humanApproved
          ? 'Approved by a human moderator and visible to readers.'
          : autoApproved
            ? 'Automatically approved and published by AI moderation with high confidence.'
            : 'Published.'
      ),
      reviewedAt: humanRecord?.reviewed_at || (autoApproved ? automatedRecord?.decided_at : null) || null,
      appealRequestedAt: null,
      humanActionLabel: humanRecord
        ? formatHumanDecisionAction(humanRecord)
        : (autoApproved ? 'Automatically approved by AI moderation' : null),
    };
  }

  return {
    stateKey: 'PENDING_REVIEW',
    status: 'FLAGGED_FOR_REVIEW',
    appealStatus: null,
    appealPending: false,
    canSubmitAppeal: false,
    isAutomated: false,
    statusLabel: 'Pending initial human review',
    headline: 'Pending initial human review',
    rejectionReason: null,
    originalRejectionReason: null,
    appealReason: null,
    appealSubmittedAt: null,
    appealResolutionReason: null,
    appealResolvedAt: null,
    isLegacyWithoutReason: false,
    isLegacyAppealWithoutReason: false,
    detail: 'This content is pending initial human review and is not published to public feeds yet.',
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
    || summary.stateKey !== 'APPROVED'
    || post.human_decision
    || summary.appealPending
    || summary.appealReason
    || summary.appealResolutionReason,
  );
  return {
    showReviewDetails,
    showSubmitAppeal: summary.canSubmitAppeal === true,
    showAppealPendingStatus: summary.stateKey === 'APPEAL_PENDING',
  };
};
