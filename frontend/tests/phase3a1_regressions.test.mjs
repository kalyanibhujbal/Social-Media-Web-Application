import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import test, { after, before } from 'node:test';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { createServer } from 'vite';
import {
  createIdempotencyKey,
  executeComposerSubmission,
  getSubmissionFeedbackTitle,
  isComposerValid,
} from '../src/components/posts/composerHelpers.js';
import {
  getPostActionVisibility,
  getUserModerationSummary,
} from '../src/utils/moderationDisplay.js';

let viteServer;

before(async () => {
  viteServer = await createServer({
    root: path.resolve(import.meta.dirname, '..'),
    server: { middlewareMode: true, hmr: false },
    appType: 'custom',
    optimizeDeps: { noDiscovery: true },
  });
});

after(async () => {
  await viteServer?.close();
});

const renderComponent = async (modulePath, exportName, props, { authUser = null } = {}) => {
  const [{ AuthContext }, mod] = await Promise.all([
    viteServer.ssrLoadModule('/src/context/AuthContext.jsx'),
    viteServer.ssrLoadModule(modulePath),
  ]);
  const Component = mod[exportName];
  return renderToStaticMarkup(
    React.createElement(
      AuthContext.Provider,
      { value: { user: authUser } },
      React.createElement(Component, props),
    ),
  );
};

test('Issue 1: pending-review submission clears draft, rotates key, and reports success', async () => {
  const submittingRef = { current: false };
  let content = 'Testing flagged submission cleanup';
  let loadingStates = [];
  let progressValues = [];
  let errorMsg = '';
  let lastResult = null;
  let resetCalls = 0;
  let createdCallbacks = 0;
  let currentKey = 'initial-key-1';
  const sentCalls = [];

  const result = await executeComposerSubmission({
    submittingRef,
    draft: { format: 'post', content },
    idempotencyKey: currentKey,
    apiClient: {
      createPost: async (submittedText, key) => {
        sentCalls.push({ submittedText, key });
        return {
          id: 'post-pending-1',
          moderation_status: 'FLAGGED_FOR_REVIEW',
          moderation_explanation: 'Pending human review before publishing.',
        };
      },
    },
    onProgress: () => {},
    setLoading: (val) => loadingStates.push(val),
    setProgress: (val) => progressValues.push(val),
    setError: (val) => { errorMsg = val; },
    setLastResult: (val) => { lastResult = val; },
    resetForm: () => {
      resetCalls += 1;
      content = '';
    },
    rotateIdempotencyKey: () => { currentKey = createIdempotencyKey(); },
    onPostCreated: () => { createdCallbacks += 1; },
  });

  assert.equal(result.skipped, false);
  assert.equal(content, '');
  assert.equal(resetCalls, 1);
  assert.equal(createdCallbacks, 1);
  assert.equal(errorMsg, '');
  assert.equal(lastResult.moderation_status, 'FLAGGED_FOR_REVIEW');
  assert.equal(getSubmissionFeedbackTitle(lastResult), 'Submitted for human review. Your draft has been cleared.');
  assert.notEqual(currentKey, 'initial-key-1');
  assert.deepEqual(sentCalls, [{ submittedText: 'Testing flagged submission cleanup', key: 'initial-key-1' }]);
  assert.deepEqual(loadingStates, [true, false]);
  assert.equal(progressValues[progressValues.length - 1], 0);
  assert.equal(submittingRef.current, false);
});

test('Issue 1: rapid double-click blocks concurrent duplicate request and allows intentional re-submission later', async () => {
  const submittingRef = { current: false };
  let resolveRequest;
  let callCount = 0;
  let currentKey = 'idem-double-click';
  let draftContent = 'Same text shared twice intentionally';
  const apiClient = {
    createPost: (text, key) => {
      callCount += 1;
      return new Promise((resolve) => {
        resolveRequest = () => resolve({ id: `post-${callCount}`, content: text, key, moderation_status: 'FLAGGED_FOR_REVIEW' });
      });
    },
  };

  const firstAttempt = executeComposerSubmission({
    submittingRef,
    draft: { format: 'post', content: draftContent },
    idempotencyKey: currentKey,
    apiClient,
    onProgress: () => {},
    setLoading: () => {},
    setProgress: () => {},
    setError: () => {},
    setLastResult: () => {},
    resetForm: () => { draftContent = ''; },
    rotateIdempotencyKey: () => { currentKey = 'idem-next-intentional'; },
    onPostCreated: () => {},
  });

  const rapidSecondAttempt = await executeComposerSubmission({
    submittingRef,
    draft: { format: 'post', content: 'Same text shared twice intentionally' },
    idempotencyKey: currentKey,
    apiClient,
    onProgress: () => {},
    setLoading: () => {},
    setProgress: () => {},
    setError: () => {},
    setLastResult: () => {},
    resetForm: () => {},
    rotateIdempotencyKey: () => {},
    onPostCreated: () => {},
  });

  assert.equal(rapidSecondAttempt.skipped, true);
  assert.equal(callCount, 1);

  resolveRequest();
  await firstAttempt;
  assert.equal(submittingRef.current, false);
  assert.equal(draftContent, '');

  // User can intentionally create another post with identical text afterwards (gets a fresh key)
  const intentionalSecond = executeComposerSubmission({
    submittingRef,
    draft: { format: 'post', content: 'Same text shared twice intentionally' },
    idempotencyKey: currentKey,
    apiClient,
    onProgress: () => {},
    setLoading: () => {},
    setProgress: () => {},
    setError: () => {},
    setLastResult: () => {},
    resetForm: () => {},
    rotateIdempotencyKey: () => {},
    onPostCreated: () => {},
  });
  resolveRequest();
  const res2 = await intentionalSecond;
  assert.equal(callCount, 2);
  assert.equal(res2.post.key, 'idem-next-intentional');
});

test('Issue 1: failed submission preserves draft, error message, and empty validation disables publish', async () => {
  assert.equal(isComposerValid({ format: 'post', content: '   ' }), false);
  assert.equal(isComposerValid({ format: 'post', content: 'Valid draft' }), true);
  assert.equal(isComposerValid({ format: 'media', selectedMedia: [] }), false);
  assert.equal(isComposerValid({ format: 'event', title: 'Meetup', content: 'Desc', eventDate: '', eventTime: '12:00', location: 'Online' }), false);
  assert.equal(isComposerValid({ format: 'article', title: 'Headline', content: '   ' }), false);

  const submittingRef = { current: false };
  let draftText = 'Preserve my draft on failure';
  let errorMsg = '';
  let resetCalls = 0;

  const res = await executeComposerSubmission({
    submittingRef,
    draft: { format: 'post', content: draftText },
    idempotencyKey: 'keep-on-failure',
    apiClient: {
      createPost: async () => {
        throw new Error('Network unavailable');
      },
    },
    onProgress: () => {},
    setLoading: () => {},
    setProgress: () => {},
    setError: (val) => { errorMsg = val; },
    setLastResult: () => {},
    resetForm: () => {
      resetCalls += 1;
      draftText = '';
    },
    rotateIdempotencyKey: () => {},
    onPostCreated: () => {},
  });

  assert.equal(Boolean(res.error), true);
  assert.equal(draftText, 'Preserve my draft on failure');
  assert.equal(resetCalls, 0);
  assert.equal(errorMsg, 'Network unavailable');
  assert.equal(submittingRef.current, false);
});

test('Issue 1 SSR: CreatePostForm disables Publish button when empty', async () => {
  const html = await renderComponent(
    '/src/components/posts/CreatePostForm.jsx',
    'CreatePostForm',
    {},
    { authUser: { id: 'u1', username: 'alice' } },
  );
  assert.match(html, /<button[^>]*type="submit"[^>]*disabled=""[^>]*>[\s\S]*Publish post/);
});

test('Issue 2 & 3: visibility helpers and PostCard/AdminModerationHistory SSR for all moderation states', async () => {
  const owner = { id: 'user-1', username: 'alice' };
  const basePrediction = {
    label: 'Offensive',
    predicted_class: 'Offensive',
    confidence: 0.88,
    confidence_level: 'HIGH',
    probabilities: { Normal: 0.08, Offensive: 0.88, 'Hate Speech': 0.04 },
  };

  // 1. Pending initial review -> View review details ONLY
  const pendingInitialPost = {
    id: 'p-pending',
    author_id: 'user-1',
    author_username: 'alice',
    content: 'Pending initial post',
    content_type: 'POST',
    created_at: '2026-12-07T08:00:00Z',
    moderation_status: 'FLAGGED_FOR_REVIEW',
    moderation_explanation: 'Pending human review before publishing.',
    ai_prediction: basePrediction,
  };
  assert.deepEqual(
    getPostActionVisibility(pendingInitialPost, { isOwner: true, hasExplanationDetails: true }),
    { showReviewDetails: true, showSubmitAppeal: false, showAppealPendingStatus: false },
  );
  const pendingHtml = await renderComponent(
    '/src/components/posts/PostCard.jsx',
    'PostCard',
    { post: pendingInitialPost, showApprovedStatus: true },
    { authUser: owner },
  );
  assert.match(pendingHtml, /View review details/);
  assert.doesNotMatch(pendingHtml, /Request human review/);
  assert.doesNotMatch(pendingHtml, /Submit appeal/);
  assert.doesNotMatch(pendingHtml, /Request review \(appeal\)/);

  // 2. Rejected (BLOCKED) -> View review details + ONE Submit appeal button, WITHOUT duplicate rejection reason text
  const rejectedPost = {
    ...pendingInitialPost,
    id: 'p-rejected',
    moderation_status: 'BLOCKED',
    admin_reviewed: true,
    rejection_reason: 'Targeted insult against a member.',
    human_decision: {
      decision: 'BLOCKED',
      review_action: 'CONFIRMED_BLOCK',
      reviewer_role: 'ADMIN',
      rejection_reason: 'Targeted insult against a member.',
      reviewed_at: '2026-12-07T08:05:00Z',
    },
  };
  assert.deepEqual(
    getPostActionVisibility(rejectedPost, { isOwner: true, hasExplanationDetails: true }),
    { showReviewDetails: true, showSubmitAppeal: true, showAppealPendingStatus: false },
  );
  const rejectedHtml = await renderComponent(
    '/src/components/posts/PostCard.jsx',
    'PostCard',
    { post: rejectedPost, showApprovedStatus: true },
    { authUser: owner },
  );
  assert.match(rejectedHtml, /View review details/);
  assert.equal((rejectedHtml.match(/Submit appeal/g) || []).length, 1);
  assert.equal((rejectedHtml.match(/Targeted insult against a member\./g) || []).length, 1);
  assert.doesNotMatch(rejectedHtml, /Request human review/);

  // 3. Appeal pending (BLOCKED with appeal_status=PENDING) -> no Submit appeal button, shows submitted appeal reason & original rejection reason
  const appealedPendingPost = {
    ...rejectedPost,
    id: 'p-appealed',
    moderation_status: 'BLOCKED',
    appeal_status: 'PENDING',
    appeal_requested_at: '2026-12-07T08:07:00Z',
    appeal: {
      id: 'app-1',
      status: 'PENDING',
      appeal_reason: 'Educational discussion, not targeted abuse.',
      submitted_at: '2026-12-07T08:07:00Z',
      original_decision: 'BLOCKED',
      original_rejection_reason: 'Targeted insult against a member.',
      is_legacy_appeal: false,
    },
  };
  const appealSummary = getUserModerationSummary(appealedPendingPost);
  assert.equal(appealSummary.stateKey, 'APPEAL_PENDING');
  assert.equal(appealSummary.appealPending, true);
  assert.equal(appealSummary.canSubmitAppeal, false);
  assert.equal(appealSummary.originalRejectionReason, 'Targeted insult against a member.');
  assert.equal(appealSummary.appealReason, 'Educational discussion, not targeted abuse.');
  const appealedHtml = await renderComponent(
    '/src/components/posts/PostCard.jsx',
    'PostCard',
    { post: appealedPendingPost, showApprovedStatus: true },
    { authUser: owner },
  );
  assert.match(appealedHtml, /View review details/);
  assert.match(appealedHtml, /Appeal pending human review/);
  assert.match(appealedHtml, /Original rejection reason:/);
  assert.match(appealedHtml, /Educational discussion, not targeted abuse\./);
  assert.doesNotMatch(appealedHtml, /Submit appeal/);
  assert.doesNotMatch(appealedHtml, /Request human review/);

  // 3b. Appeal accepted & Appeal rejected distinct states
  const appealAcceptedPost = {
    ...rejectedPost,
    id: 'p-appeal-accepted',
    moderation_status: 'APPROVED',
    appeal_status: 'ACCEPTED',
    appeal: {
      id: 'app-2',
      status: 'ACCEPTED',
      appeal_reason: 'Benign context confirmed.',
      submitted_at: '2026-12-07T08:07:00Z',
      original_decision: 'BLOCKED',
      original_rejection_reason: 'Targeted insult against a member.',
      resolution_reason: 'Context reviewed and approved.',
      resolved_at: '2026-12-07T08:15:00Z',
      is_legacy_appeal: false,
    },
  };
  const acceptedHtml = await renderComponent(
    '/src/components/posts/PostCard.jsx',
    'PostCard',
    { post: appealAcceptedPost, showApprovedStatus: true },
    { authUser: owner },
  );
  assert.match(acceptedHtml, /Appeal accepted — published/);
  assert.match(acceptedHtml, /Context reviewed and approved\./);
  assert.doesNotMatch(acceptedHtml, /Submit appeal/);

  const appealRejectedPost = {
    ...rejectedPost,
    id: 'p-appeal-rejected',
    moderation_status: 'BLOCKED',
    appeal_status: 'REJECTED',
    appeal: {
      id: 'app-3',
      status: 'REJECTED',
      appeal_reason: 'Please reconsider.',
      submitted_at: '2026-12-07T08:07:00Z',
      original_decision: 'BLOCKED',
      original_rejection_reason: 'Targeted insult against a member.',
      resolution_reason: 'Policy violation confirmed on appeal.',
      resolved_at: '2026-12-07T08:16:00Z',
      is_legacy_appeal: false,
    },
  };
  const appealRejectedHtml = await renderComponent(
    '/src/components/posts/PostCard.jsx',
    'PostCard',
    { post: appealRejectedPost, showApprovedStatus: true },
    { authUser: owner },
  );
  assert.match(appealRejectedHtml, /Appeal rejected — content remains unpublished/);
  assert.match(appealRejectedHtml, /Policy violation confirmed on appeal\./);
  assert.doesNotMatch(appealRejectedHtml, /Submit appeal/);

  // 3c. Legacy appeal record without appeal_reason renders unavailable message conservatively
  const legacyAppealPost = {
    ...rejectedPost,
    id: 'p-legacy-appeal',
    moderation_status: 'FLAGGED_FOR_REVIEW',
    admin_reviewed: false,
    appeal_requested_at: '2026-12-07T07:59:58Z',
  };
  const legacyHtml = await renderComponent(
    '/src/components/posts/PostCard.jsx',
    'PostCard',
    { post: legacyAppealPost, showApprovedStatus: true },
    { authUser: owner },
  );
  assert.match(legacyHtml, /Submitted appeal reason unavailable/);
  assert.doesNotMatch(legacyHtml, /Submit appeal/);

  // 4. Approved -> No appeal/review request buttons
  const approvedPost = {
    ...pendingInitialPost,
    id: 'p-approved',
    moderation_status: 'APPROVED',
    admin_reviewed: true,
    moderation_explanation: 'Approved by human moderator and published.',
    human_decision: {
      decision: 'APPROVED',
      review_action: 'OVERRIDDEN_APPROVE',
      reviewer_role: 'ADMIN',
      reviewed_at: '2026-12-07T08:10:00Z',
    },
  };
  assert.deepEqual(
    getPostActionVisibility(approvedPost, { isOwner: true, hasExplanationDetails: true }),
    { showReviewDetails: true, showSubmitAppeal: false, showAppealPendingStatus: false },
  );
  const approvedHtml = await renderComponent(
    '/src/components/posts/PostCard.jsx',
    'PostCard',
    { post: approvedPost, showApprovedStatus: true },
    { authUser: owner },
  );
  assert.doesNotMatch(approvedHtml, /Submit appeal/);
  assert.doesNotMatch(approvedHtml, /Request human review/);

  // 5. AdminModerationHistory and AppealsQueuePanel SSR checks
  const adminHistoryHtml = await renderComponent(
    '/src/components/admin/AdminModerationHistory.jsx',
    'AdminModerationHistory',
    {
      history: [{
        content_id: 'p-appealed',
        content_type: 'post',
        ai_label: 'Offensive',
        confidence: 0.88,
        action_taken: 'FLAGGED_FOR_REVIEW',
        timestamp: '2026-12-07T08:00:00Z',
        appeal_requested_at: '2026-12-07T08:07:00Z',
        human_review: {
          decision: 'BLOCKED',
          review_action: 'CONFIRMED_BLOCK',
          reviewer_role: 'ADMIN',
          rejection_reason: 'Targeted insult against a member.',
        },
      }],
    },
  );
  assert.match(adminHistoryHtml, /Prior: BLOCKED \(ADMIN\) · Appealed for re-review/);

  const appealsQueueHtml = await renderComponent(
    '/src/components/admin/AppealsQueuePanel.jsx',
    'AppealsQueuePanel',
    {
      appeals: [{
        id: 'app-queue-1',
        content_id: 'c-1',
        content_type: 'comment',
        content: 'Blocked comment awaiting appeal',
        content_moderation_status: 'BLOCKED',
        original_rejection_reason: 'Rude phrasing.',
        appeal_reason: 'Misunderstood sarcasm.',
        submitted_at: '2026-12-07T08:07:00Z',
        status: 'PENDING',
      }],
    },
  );
  assert.match(appealsQueueHtml, /Blocked comment awaiting appeal/);
  assert.match(appealsQueueHtml, /Rude phrasing\./);
  assert.match(appealsQueueHtml, /Misunderstood sarcasm\./);
  assert.match(appealsQueueHtml, /Accept appeal/);
  assert.match(appealsQueueHtml, /Reject appeal/);

  // 6. UserCommentList renders Submit appeal on rejected comment and hides it when pending/rejected appeal
  const commentsHtml = await renderComponent(
    '/src/components/dashboard/UserCommentList.jsx',
    'UserCommentList',
    {
      comments: [
        {
          id: 'c-elig',
          content: 'Comment eligible for appeal',
          moderation_status: 'BLOCKED',
          rejection_reason: 'Too harsh.',
          ai_prediction: basePrediction,
          created_at: '2026-12-07T08:00:00Z',
        },
        {
          id: 'c-pend',
          content: 'Comment appeal pending',
          moderation_status: 'BLOCKED',
          appeal_status: 'PENDING',
          rejection_reason: 'Harsh tone.',
          appeal: {
            id: 'ca-1',
            status: 'PENDING',
            appeal_reason: 'Clarified intent.',
            submitted_at: '2026-12-07T08:02:00Z',
            original_rejection_reason: 'Harsh tone.',
          },
          ai_prediction: basePrediction,
          created_at: '2026-12-07T08:01:00Z',
        },
      ],
    },
  );
  assert.equal((commentsHtml.match(/Submit appeal/g) || []).length, 1);
  assert.match(commentsHtml, /Clarified intent\./);
  assert.match(commentsHtml, /Appeal pending/);

  // 7. AppealSubmissionModal disables Submit appeal until >= 5 chars
  const appealModalHtml = await renderComponent(
    '/src/components/moderation/AppealSubmissionModal.jsx',
    'AppealSubmissionModal',
    {
      item: rejectedPost,
      contentType: 'post',
    },
  );
  assert.match(appealModalHtml, /Appeal rejected post/);
  assert.match(appealModalHtml, /Targeted insult against a member\./);
  assert.match(appealModalHtml, /<button[^>]*type="submit"[^>]*disabled=""[^>]*>Submit appeal<\/button>/);

  // 8. Dashboard no longer contains redundant Request review (appeal) action
  const dashboardSource = await fs.readFile(
    path.resolve(import.meta.dirname, '../src/pages/Dashboard.jsx'),
    'utf8',
  );
  assert.doesNotMatch(dashboardSource, /Request review \(appeal\)/);

  // 9. Final Phase: Automatic approval & automatic blocking UI distinctions + appeal support
  const autoApprovedPost = {
    id: 'p-auto-approved',
    author_id: 'user-1',
    author_username: 'alice',
    content: 'Thoughtful community science update.',
    content_type: 'POST',
    created_at: '2026-12-07T09:00:00Z',
    moderation_status: 'APPROVED',
    decision_source: 'AUTOMATIC',
    admin_reviewed: false,
    automated_decision: {
      decision: 'APPROVED',
      decision_source: 'AUTOMATIC',
      predicted_class: 'Normal',
      confidence: 0.99,
      decided_at: '2026-12-07T09:00:00Z',
    },
    ai_prediction: { label: 'Normal', predicted_class: 'Normal', confidence: 0.99, confidence_level: 'HIGH', probabilities: { Normal: 0.99, Offensive: 0.005, 'Hate Speech': 0.005 } },
  };
  assert.equal(getSubmissionFeedbackTitle(autoApprovedPost), 'Automatically approved and published.');
  const autoApprovedHtml = await renderComponent(
    '/src/components/posts/PostCard.jsx',
    'PostCard',
    { post: autoApprovedPost, showApprovedStatus: true },
    { authUser: owner },
  );
  assert.match(autoApprovedHtml, /Automatically approved and published/);
  assert.doesNotMatch(autoApprovedHtml, /Approved by human moderation/);

  const autoBlockedPost = {
    id: 'p-auto-blocked',
    author_id: 'user-1',
    author_username: 'alice',
    content: 'Hostile insult sample',
    content_type: 'POST',
    created_at: '2026-12-07T09:05:00Z',
    moderation_status: 'BLOCKED',
    decision_source: 'AUTOMATIC',
    admin_reviewed: false,
    rejection_reason: 'Automatically blocked by OpenVibe AI moderation for high-confidence offensive language (98.0% model confidence).',
    automated_decision: {
      decision_id: 'auto-dec-1',
      decision: 'BLOCKED',
      decision_source: 'AUTOMATIC',
      predicted_class: 'Offensive',
      confidence: 0.98,
      reason: 'Automatically blocked by OpenVibe AI moderation for high-confidence offensive language (98.0% model confidence).',
      decided_at: '2026-12-07T09:05:00Z',
    },
    ai_prediction: { label: 'Offensive', predicted_class: 'Offensive', confidence: 0.98, confidence_level: 'HIGH', probabilities: { Normal: 0.01, Offensive: 0.98, 'Hate Speech': 0.01 } },
  };
  assert.match(getSubmissionFeedbackTitle(autoBlockedPost), /Automatically blocked and not published/);
  const autoBlockedSummary = getUserModerationSummary(autoBlockedPost);
  assert.equal(autoBlockedSummary.isAutomated, true);
  assert.equal(autoBlockedSummary.canSubmitAppeal, true);
  const autoBlockedHtml = await renderComponent(
    '/src/components/posts/PostCard.jsx',
    'PostCard',
    { post: autoBlockedPost, showApprovedStatus: true },
    { authUser: owner },
  );
  assert.match(autoBlockedHtml, /Automatically blocked by AI moderation \(not published\)/);
  assert.doesNotMatch(autoBlockedHtml, /Rejected by human moderation/);
  assert.equal((autoBlockedHtml.match(/Submit appeal/g) || []).length, 1);
  assert.equal((autoBlockedHtml.match(/Automatically blocked by OpenVibe AI moderation for high-confidence offensive language/g) || []).length, 1);

  const autoHistoryHtml = await renderComponent(
    '/src/components/admin/AdminModerationHistory.jsx',
    'AdminModerationHistory',
    {
      history: [{
        content_id: 'p-auto-blocked',
        content_type: 'post',
        ai_label: 'Offensive',
        confidence: 0.98,
        action_taken: 'BLOCKED',
        decision_source: 'AUTOMATIC',
        automated_decision: { decision: 'BLOCKED', reason: 'High-confidence offensive language' },
        timestamp: '2026-12-07T09:05:00Z',
      }],
    },
  );
  assert.match(autoHistoryHtml, /BLOCKED \(AUTOMATIC\)/);
  assert.match(autoHistoryHtml, /High-confidence offensive language/);
});
