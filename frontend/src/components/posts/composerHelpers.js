let keyCounter = 0;

export const createIdempotencyKey = () => {
  if (typeof globalThis.crypto?.randomUUID === 'function') {
    return globalThis.crypto.randomUUID();
  }
  keyCounter += 1;
  return `openvibe-${Date.now().toString(36)}-${keyCounter.toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
};

export const isComposerValid = ({
  format = 'post',
  content = '',
  title = '',
  eventDate = '',
  eventTime = '',
  location = '',
  selectedMedia = [],
}) => {
  if (format === 'media') {
    return Array.isArray(selectedMedia) && selectedMedia.length > 0;
  }
  if (format === 'event') {
    return Boolean(
      title.trim()
      && eventDate
      && eventTime
      && location.trim()
      && content.trim(),
    );
  }
  if (format === 'article') {
    return Boolean(title.trim() && content.trim());
  }
  return Boolean(content.trim());
};

export const getSubmissionFeedbackTitle = (post) => {
  if (!post) return '';
  if (post.moderation_status === 'APPROVED') {
    return post.decision_source === 'AUTOMATIC'
      ? 'Automatically approved and published.'
      : 'Your content is live.';
  }
  if (post.moderation_status === 'FLAGGED_FOR_REVIEW') {
    return 'Submitted for human review. Your draft has been cleared.';
  }
  if (post.moderation_status === 'BLOCKED') {
    return post.decision_source === 'AUTOMATIC'
      ? 'Automatically blocked and not published. You can view the reason or appeal in your dashboard.'
      : 'Your content was not published.';
  }
  return 'Your submission was recorded.';
};

export const executeComposerSubmission = async ({
  submittingRef,
  draft,
  idempotencyKey,
  apiClient,
  onProgress,
  setLoading,
  setProgress,
  setError,
  setLastResult,
  resetForm,
  rotateIdempotencyKey,
  onPostCreated,
}) => {
  if (submittingRef.current) {
    return { skipped: true };
  }
  if (!isComposerValid(draft)) {
    const message = draft.format === 'media'
      ? 'Choose at least one photo or video first.'
      : 'Enter content before publishing.';
    setError(message);
    return { skipped: true, validationError: message };
  }

  submittingRef.current = true;
  setLoading(true);
  setProgress(0);
  setError('');
  setLastResult(null);

  try {
    let post;
    if (draft.format === 'post') {
      post = await apiClient.createPost(draft.content.trim(), idempotencyKey);
    } else if (draft.format === 'media') {
      post = await apiClient.createMediaPost(
        draft.content.trim(),
        draft.selectedMedia.map((item) => item.file),
        onProgress,
        idempotencyKey,
      );
    } else if (draft.format === 'event') {
      post = await apiClient.createEvent(
        {
          title: draft.title.trim(),
          description: draft.content.trim(),
          eventDate: draft.eventDate,
          eventTime: draft.eventTime,
          location: draft.location.trim(),
          coverImage: draft.coverImage?.file,
        },
        onProgress,
        idempotencyKey,
      );
    } else {
      post = await apiClient.createArticle(
        {
          title: draft.title.trim(),
          content: draft.content.trim(),
          coverImage: draft.coverImage?.file,
        },
        onProgress,
        idempotencyKey,
      );
    }

    resetForm();
    rotateIdempotencyKey();
    setProgress(0);
    setLastResult(post);
    onPostCreated?.(post);
    return { skipped: false, post };
  } catch (err) {
    setError(err?.message || 'Your content could not be submitted. Please try again.');
    return { skipped: false, error: err };
  } finally {
    submittingRef.current = false;
    setLoading(false);
  }
};
