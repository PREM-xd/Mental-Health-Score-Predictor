(() => {
  "use strict";

  const auth = window.MentalWellAuth;
  const VOTES = [
    { type: "up", label: "Upvote", icon: "↑" },
    { type: "down", label: "Downvote", icon: "↓" },
  ];

  const postForm = document.getElementById("post-form");
  const postInput = document.getElementById("post-content");
  const shareButton = postForm.querySelector('button[type="submit"]');
  const charCount = document.getElementById("post-char-count");
  const feed = document.getElementById("community-feed");
  const feedCount = document.getElementById("feed-count");
  const sortLatestButton = document.getElementById("sort-latest");
  const sortPopularButton = document.getElementById("sort-popular");
  const sortDiscussedButton = document.getElementById("sort-discussed");
  const searchInput = document.getElementById("post-search");
  const communityStatus = document.getElementById("community-status");
  const authPrompt = document.getElementById("auth-prompt-dialog");
  const reportDialog = document.getElementById("report-dialog");
  const reportForm = document.getElementById("report-form");
  const reportReason = document.getElementById("report-reason");
  const reportStatus = document.getElementById("report-status");
  const cancelReport = document.getElementById("cancel-report");
  const closeAuthPrompt = document.querySelector("[data-close-auth-prompt]");

  let currentUser = null;
  let posts = [];
  let sortMode = "latest";
  let searchQuery = "";
  let pendingAction = null;
  let resumingAuthentication = false;
  let searchTimer = null;
  const expandedComments = new Set();

  function showStatus(element, message, kind = "info") {
    element.textContent = message;
    element.dataset.kind = kind;
    element.hidden = false;
  }

  function clearStatus(element) {
    element.textContent = "";
    element.hidden = true;
    delete element.dataset.kind;
  }

  function request(path, options = {}) {
    return auth.request(`/api/unfiltered${path}`, options);
  }

  function requireLogin(action) {
    if (currentUser) {
      return true;
    }
    pendingAction = action;
    if (!authPrompt.open) {
      authPrompt.showModal();
    }
    return false;
  }

  async function submitPost(content) {
    shareButton.disabled = true;
    try {
      const result = await request("/posts", {
        method: "POST",
        body: JSON.stringify({ content }),
      });
      posts.unshift(result.post);
      renderPosts();
      postForm.reset();
      charCount.textContent = "0 / 500";
      clearStatus(communityStatus);
      showStatus(communityStatus, "Your post was shared anonymously.");
    } catch (error) {
      showStatus(communityStatus, error.message, "error");
    } finally {
      shareButton.disabled = false;
    }
  }

  async function submitComment(postId, content) {
    try {
      const result = await request(`/posts/${postId}/comments`, {
        method: "POST",
        body: JSON.stringify({ content }),
      });
      const post = posts.find((item) => item.id === postId);
      if (post) {
        post.comments.push(result.comment);
        post.comment_count = post.comments.length;
        expandedComments.add(post.id);
        renderPosts();
      }
      clearStatus(communityStatus);
    } catch (error) {
      showStatus(communityStatus, error.message, "error");
    }
  }

  async function toggleVote(postId, voteType) {
    const post = posts.find((item) => item.id === postId);
    if (!post) {
      return;
    }
    const wasActive = post.my_vote === voteType;
    try {
      const result = await request(
        `/posts/${postId}/votes/${voteType}`,
        { method: wasActive ? "DELETE" : "PUT" },
      );
      post.vote_counts = result.vote_counts;
      post.my_vote = result.my_vote;
      clearStatus(communityStatus);
      if (sortMode !== "latest") {
        await loadPosts();
      } else {
        updatePostActions(post);
      }
    } catch (error) {
      showStatus(communityStatus, error.message, "error");
    }
  }

  async function toggleSavedPost(postId) {
    const post = posts.find((item) => item.id === postId);
    if (!post) {
      return;
    }
    try {
      const result = await request(
        `/posts/${postId}/saved`,
        { method: post.is_saved ? "DELETE" : "PUT" },
      );
      post.is_saved = result.saved;
      updatePostActions(post);
      clearStatus(communityStatus);
      showStatus(communityStatus, result.saved ? "Post saved to My Activity." : "Post removed from My Activity.");
    } catch (error) {
      showStatus(communityStatus, error.message, "error");
    }
  }

  function createShareLink(postId) {
    const url = new URL("unfiltered.html", location.href);
    url.searchParams.set("post", postId);
    url.hash = "unfiltered";
    return url.href;
  }

  async function sharePost(postId) {
    const url = createShareLink(postId);
    try {
      if (navigator.share) {
        await navigator.share({ title: "Unfiltered community post", url });
      } else if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(url);
        showStatus(communityStatus, "Post link copied.");
      } else {
        window.prompt("Copy this post link:", url);
      }
    } catch (error) {
      if (error.name !== "AbortError") {
        showStatus(communityStatus, "Could not share the post link.", "error");
      }
    }
  }

  function createElement(tag, className, text) {
    const element = document.createElement(tag);
    if (className) {
      element.className = className;
    }
    if (text !== undefined) {
      element.textContent = text;
    }
    return element;
  }

  function formatTimestamp(value) {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) {
      return { dateTime: "", text: "Time unavailable" };
    }
    const secondsAgo = Math.max(0, Math.floor((Date.now() - date.getTime()) / 1000));
    let text;
    if (secondsAgo < 60) {
      text = "just now";
    } else if (secondsAgo < 3600) {
      text = `${Math.floor(secondsAgo / 60)} min ago`;
    } else if (secondsAgo < 86400) {
      text = `${Math.floor(secondsAgo / 3600)} hr ago`;
    } else if (secondsAgo < 604800) {
      const days = Math.floor(secondsAgo / 86400);
      text = `${days} day${days === 1 ? "" : "s"} ago`;
    } else {
      text = new Intl.DateTimeFormat(undefined, {
        month: "short",
        day: "numeric",
        year: "numeric",
      }).format(date);
    }
    return {
      dateTime: date.toISOString(),
      text,
    };
  }

  function createTimestamp(value, className) {
    const time = createElement("time", className);
    const formatted = formatTimestamp(value);
    time.dateTime = formatted.dateTime;
    time.textContent = formatted.text;
    return time;
  }

  function createActionButton(label, className, handler) {
    const button = createElement("button", className, label);
    button.type = "button";
    button.addEventListener("click", handler);
    return button;
  }

  function openReportDialog(targetType, targetId) {
    reportForm.dataset.targetType = targetType;
    reportForm.dataset.targetId = targetId;
    reportForm.reset();
    clearStatus(reportStatus);
    reportDialog.showModal();
  }

  function createReportButton(targetType, targetId) {
    return createActionButton("Report", "report-button", () => {
      openReportDialog(targetType, targetId);
    });
  }

  function createDeleteButton(kind, id, ownedByMe, onDelete) {
    if (!ownedByMe) {
      return null;
    }

    return createActionButton("Delete", "delete-button", async (event) => {
      if (!window.confirm("Delete this content? This cannot be undone.")) {
        return;
      }

      const button = event.currentTarget;
      button.disabled = true;
      try {
        await request(
          kind === "post" ? `/posts/${id}` : `/comments/${id}`,
          { method: "DELETE" },
        );
        onDelete();
      } catch (error) {
        button.disabled = false;
        showStatus(communityStatus, error.message, "error");
      }
    });
  }

  function createCommentNode(post, comment) {
    const wrapper = createElement("article", "comment");
    const header = createElement("div", "comment-header");
    const meta = createElement("div", "comment-meta");
    meta.append(
      createElement("span", "comment-author", "Anonymous"),
      createTimestamp(comment.created_at, "comment-date"),
    );

    const controls = createElement("div", "post-controls");
    const deleteButton = createDeleteButton("comment", comment.id, comment.owned_by_me, () => {
      post.comments = post.comments.filter((item) => item.id !== comment.id);
      post.comment_count = post.comments.length;
      renderPosts();
    });
    if (deleteButton) {
      controls.append(deleteButton);
    }
    controls.append(createReportButton("comment", comment.id));
    header.append(meta, controls);

    const content = createElement("p", "comment-content", comment.content);
    wrapper.append(header, content);
    return wrapper;
  }

  function createVoteButton(post, vote) {
    const active = post.my_vote === vote.type;
    const count = post.vote_counts[vote.type] || 0;
    const button = createElement("button", `vote-button vote-${vote.type}`);
    button.type = "button";
    button.dataset.vote = vote.type;
    button.title = `${vote.label}: ${count}`;
    button.setAttribute("aria-label", `${vote.label}, ${count} votes`);
    button.setAttribute("aria-pressed", String(active));
    button.append(createElement("span", "vote-icon", vote.icon));
    if (vote.type === "up") {
      button.append(
        createElement("span", "vote-count", String(post.vote_counts.up || 0)),
      );
    }

    button.addEventListener("click", async () => {
      if (!currentUser) {
        requireLogin(() => toggleVote(post.id, vote.type));
        return;
      }
      button.disabled = true;
      try {
        await toggleVote(post.id, vote.type);
      } finally {
        button.disabled = false;
      }
    });
    return button;
  }

  function createSaveButton(post) {
    const button = createActionButton(
      post.is_saved ? "Saved" : "Save",
      "save-button",
      () => {
        if (!currentUser) {
          requireLogin(() => toggleSavedPost(post.id));
          return;
        }
        toggleSavedPost(post.id);
      },
    );
    button.dataset.savePost = post.id;
    button.setAttribute("aria-pressed", String(post.is_saved));
    return button;
  }

  function updatePostActions(post) {
    const card = [...feed.querySelectorAll(".post-card")]
      .find((item) => item.dataset.postId === post.id);
    if (!card) {
      return;
    }
    for (const button of card.querySelectorAll(".vote-button")) {
      const type = button.dataset.vote;
      const selected = post.my_vote === type;
      button.setAttribute("aria-pressed", String(selected));
      button.classList.toggle("is-active", selected);
      button.title = `${type === "up" ? "Upvote" : "Downvote"}: ${post.vote_counts[type]}`;
      button.setAttribute(
        "aria-label",
        `${type === "up" ? "Upvote" : "Downvote"}, ${post.vote_counts[type]} votes`,
      );
      const count = button.querySelector(".vote-count");
      if (count) {
        count.textContent = String(post.vote_counts.up);
      }
    }
    const saveButton = card.querySelector("[data-save-post]");
    if (saveButton) {
      saveButton.textContent = post.is_saved ? "Saved" : "Save";
      saveButton.setAttribute("aria-pressed", String(post.is_saved));
    }
  }

  function createCommentForm(post) {
    const form = createElement("form", "comment-form");
    const input = createElement("textarea", "comment-input");
    input.name = "content";
    input.rows = 1;
    input.maxLength = 2000;
    input.required = true;
    input.placeholder = "Leave a supportive reply...";
    input.setAttribute("aria-label", "Write an anonymous comment");

    const submit = createElement("button", "share-button", "Reply anonymously");
    submit.type = "submit";
    form.append(input, submit);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const content = input.value.trim();
      if (!content) {
        input.focus();
        return;
      }

      submit.disabled = true;
      try {
        if (!currentUser) {
          requireLogin(() => submitComment(post.id, content));
          return;
        }
        await submitComment(post.id, content);
      } finally {
        submit.disabled = false;
      }
    });
    return form;
  }

  function createPostNode(post) {
    const card = createElement("article", "post-card");
    card.dataset.postId = post.id;

    const header = createElement("header", "post-header");
    const identity = createElement("div", "post-identity");
    const avatar = createElement("span", "post-avatar");
    avatar.setAttribute("aria-hidden", "true");
    identity.append(avatar);
    const meta = createElement("div", "post-meta");
    meta.append(
      createElement("span", "post-author", "Anonymous"),
      createTimestamp(post.created_at, "post-date"),
    );
    identity.append(meta);

    const controls = createElement("details", "post-menu");
    const menuTrigger = createElement("summary", "post-menu-trigger", "•••");
    menuTrigger.setAttribute("aria-label", "More post actions");
    const menuItems = createElement("div", "post-menu-items");
    const deleteButton = createDeleteButton("post", post.id, post.owned_by_me, () => {
      expandedComments.delete(post.id);
      posts = posts.filter((item) => item.id !== post.id);
      renderPosts();
    });
    if (deleteButton) {
      menuItems.append(deleteButton);
    }
    menuItems.append(createReportButton("post", post.id));
    controls.append(menuTrigger, menuItems);
    header.append(identity, controls);

    const postText = createElement("div", "post-text");
    const [headline, ...bodyLines] = post.content.trim().split(/\r?\n/);
    if (bodyLines.length > 0) {
      postText.append(createElement("h3", "post-headline", headline));
      const body = bodyLines.join("\n").trim();
      if (body) {
        postText.append(createElement("p", "post-content", body));
      }
    } else {
      postText.append(createElement("h3", "post-headline", headline));
    }

    const footer = createElement("div", "post-footer");
    const voting = createElement("div", "post-voting");
    voting.setAttribute("role", "group");
    voting.setAttribute("aria-label", "Vote on this post");
    for (const vote of VOTES) {
      voting.append(createVoteButton(post, vote));
    }
    const replyCount = createElement("button", "comment-toggle");
    replyCount.type = "button";
    replyCount.setAttribute(
      "aria-label",
      `${expandedComments.has(post.id) ? "Hide" : "View"} ${post.comment_count} ${
        post.comment_count === 1 ? "comment" : "comments"
      }`,
    );
    replyCount.setAttribute("aria-expanded", String(expandedComments.has(post.id)));
    replyCount.append(
      createElement("span", "comment-icon"),
      createElement("span", "comment-count", String(post.comment_count)),
    );
    replyCount.addEventListener("click", () => {
      if (expandedComments.has(post.id)) {
        expandedComments.delete(post.id);
      } else {
        expandedComments.add(post.id);
      }
      renderPosts();
    });
    const actions = createElement("div", "post-actions");
    actions.append(
      createSaveButton(post),
      createActionButton("Share", "share-post-button", () => sharePost(post.id)),
    );
    footer.append(voting, replyCount, actions);

    const commentsSection = createElement("section", "comments-section");
    commentsSection.setAttribute("aria-label", "Anonymous comments");
    commentsSection.hidden = !expandedComments.has(post.id);
    const commentsHeading = createElement(
      "h3",
      "sr-only",
      `Comments on post: ${post.comment_count}`,
    );
    const commentList = createElement("div", "comment-list");
    for (const comment of post.comments) {
      commentList.append(createCommentNode(post, comment));
    }
    commentsSection.append(commentsHeading, commentList, createCommentForm(post));
    card.append(header, postText, footer, commentsSection);
    return card;
  }

  function renderPosts() {
    feed.replaceChildren();
    feedCount.textContent = `${posts.length} ${posts.length === 1 ? "post" : "posts"}`;

    if (posts.length === 0) {
      feed.append(
        createElement(
          "p",
          "feed-empty",
          searchQuery
            ? "No public discussions match your search."
            : "No posts yet. If something is on your mind, you can start the conversation.",
        ),
      );
      return;
    }

    const visiblePosts = [...posts].sort((first, second) => {
      const firstDate = new Date(first.created_at).getTime();
      const secondDate = new Date(second.created_at).getTime();
      if (sortMode === "popular") {
        const score = (post) => post.vote_counts.up - post.vote_counts.down;
        const popularityDifference = score(second) - score(first);
        if (popularityDifference !== 0) {
          return popularityDifference;
        }
      } else if (sortMode === "discussed") {
        const discussionDifference = second.comment_count - first.comment_count;
        if (discussionDifference !== 0) {
          return discussionDifference;
        }
      }
      return secondDate - firstDate;
    });

    for (const post of visiblePosts) {
      feed.append(createPostNode(post));
    }
  }

  function setSortMode(mode) {
    sortMode = mode;
    for (const [button, selectedMode] of [
      [sortLatestButton, "latest"],
      [sortPopularButton, "popular"],
      [sortDiscussedButton, "discussed"],
    ]) {
      const selected = mode === selectedMode;
      button.classList.toggle("is-active", selected);
      button.setAttribute("aria-pressed", String(selected));
    }
    loadPosts();
  }

  sortLatestButton.addEventListener("click", () => setSortMode("latest"));
  sortPopularButton.addEventListener("click", () => setSortMode("popular"));
  sortDiscussedButton.addEventListener("click", () => setSortMode("discussed"));

  async function loadPosts() {
    try {
      const params = new URLSearchParams({ sort: sortMode, limit: "100" });
      if (searchQuery) {
        params.set("q", searchQuery);
      }
      const result = await request(`/posts?${params}`);
      posts = result.posts;
      const sharedPostId = new URLSearchParams(location.search).get("post");
      if (sharedPostId && !posts.some((post) => post.id === sharedPostId)) {
        const shared = await request(`/posts/${encodeURIComponent(sharedPostId)}`);
        posts.unshift(shared.post);
      }
      renderPosts();
      if (sharedPostId) {
        [...feed.querySelectorAll(".post-card")]
          .find((card) => card.dataset.postId === sharedPostId)
          ?.scrollIntoView({ behavior: "smooth", block: "center" });
      }
    } catch (error) {
      feed.replaceChildren(createElement("p", "feed-empty", error.message));
      feedCount.textContent = "Feed unavailable";
    }
  }

  postInput.addEventListener("input", () => {
    charCount.textContent = `${postInput.value.length} / 500`;
  });

  searchInput.addEventListener("input", () => {
    window.clearTimeout(searchTimer);
    searchTimer = window.setTimeout(() => {
      searchQuery = searchInput.value.trim();
      loadPosts();
    }, 250);
  });

  postForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearStatus(communityStatus);
    const content = postInput.value.trim();
    if (!content) {
      postInput.focus();
      return;
    }
    if (!currentUser) {
      requireLogin(() => submitPost(content));
      return;
    }
    await submitPost(content);
  });

  reportForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearStatus(reportStatus);
    const submit = reportForm.querySelector('button[type="submit"]');
    submit.disabled = true;
    try {
      await request("/reports", {
        method: "POST",
        body: JSON.stringify({
          target_type: reportForm.dataset.targetType,
          target_id: reportForm.dataset.targetId,
          reason: reportReason.value.trim(),
        }),
      });
      reportDialog.close();
      showStatus(communityStatus, "Thank you. Your report was sent for review.");
    } catch (error) {
      showStatus(reportStatus, error.message, "error");
    } finally {
      submit.disabled = false;
    }
  });

  cancelReport.addEventListener("click", () => reportDialog.close());
  closeAuthPrompt.addEventListener("click", () => {
    pendingAction = null;
    authPrompt.close();
  });

  async function resumePendingAction() {
    if (!pendingAction || resumingAuthentication) {
      return;
    }
    resumingAuthentication = true;
    try {
      await auth.refreshSession();
      currentUser = auth.currentUser;
      if (!currentUser) {
        return;
      }
      await loadPosts();
      authPrompt.close();
      const action = pendingAction;
      pendingAction = null;
      await action();
    } finally {
      resumingAuthentication = false;
    }
  }

  window.addEventListener("message", (event) => {
    if (
      event.origin === location.origin
      && event.data?.type === "mentalwell:authenticated"
    ) {
      resumePendingAction();
    }
  });
  window.addEventListener("focus", resumePendingAction);
  window.addEventListener("mentalwell:auth-state", () => {
    currentUser = auth.currentUser;
  });

  auth.ready.then(async () => {
    currentUser = auth.currentUser;
    await loadPosts();
  });
})();
