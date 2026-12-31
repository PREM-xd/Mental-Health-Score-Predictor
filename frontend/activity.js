(() => {
  "use strict";

  const content = document.getElementById("activity-content");
  const status = document.getElementById("activity-status");

  function showStatus(message, kind = "info") {
    status.textContent = message;
    status.dataset.kind = kind;
    status.hidden = false;
  }

  function postLink(postId) {
    const link = document.createElement("a");
    link.href = `unfiltered.html?post=${encodeURIComponent(postId)}#unfiltered`;
    link.textContent = "View discussion";
    return link;
  }

  function addAction(parent, label, handler) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = label;
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        await handler();
        await loadActivity();
      } catch (error) {
        showStatus(error.message, "error");
        button.disabled = false;
      }
    });
    parent.append(button);
  }

  function renderSection(title, items, renderItem) {
    const section = document.createElement("section");
    section.className = "activity-section";
    const heading = document.createElement("h2");
    heading.textContent = title;
    const list = document.createElement("div");
    list.className = "activity-list";
    if (items.length === 0) {
      const empty = document.createElement("p");
      empty.className = "activity-empty";
      empty.textContent = "Nothing here yet.";
      list.append(empty);
    } else {
      for (const item of items) {
        list.append(renderItem(item));
      }
    }
    section.append(heading, list);
    return section;
  }

  function renderPost(post, type = "post") {
    const item = document.createElement("article");
    item.className = "activity-item";
    const author = document.createElement("strong");
    author.textContent = "Anonymous";
    const text = document.createElement("span");
    text.textContent = post.content;
    const meta = document.createElement("span");
    meta.className = "activity-meta";
    meta.textContent = new Date(post.created_at).toLocaleString();
    const actions = document.createElement("div");
    actions.className = "activity-actions";
    actions.append(postLink(post.id));
    if (type === "post") {
      addAction(actions, "Delete post", async () => {
        await window.MentalWellAuth.request(
          `/api/unfiltered/posts/${post.id}`,
          { method: "DELETE" },
        );
      });
    } else if (type === "saved") {
      addAction(actions, "Unsave", async () => {
        await window.MentalWellAuth.request(
          `/api/unfiltered/posts/${post.id}/saved`,
          { method: "DELETE" },
        );
      });
    }
    item.append(author, text, meta, actions);
    return item;
  }

  function renderComment(comment) {
    const item = document.createElement("article");
    item.className = "activity-item";
    const author = document.createElement("strong");
    author.textContent = "Anonymous";
    const parent = document.createElement("span");
    parent.textContent = `On: ${comment.post_content}`;
    const text = document.createElement("span");
    text.textContent = comment.content;
    const meta = document.createElement("span");
    meta.className = "activity-meta";
    meta.textContent = new Date(comment.created_at).toLocaleString();
    const actions = document.createElement("div");
    actions.className = "activity-actions";
    actions.append(postLink(comment.post_id));
    addAction(actions, "Delete comment", async () => {
      await window.MentalWellAuth.request(
        `/api/unfiltered/comments/${comment.id}`,
        { method: "DELETE" },
      );
    });
    item.append(author, parent, text, meta, actions);
    return item;
  }

  function renderVote(vote) {
    const item = renderPost(vote.post, "vote");
    const label = document.createElement("span");
    label.className = "activity-meta";
    label.textContent = vote.vote_type === "up" ? "Upvoted" : "Downvoted";
    item.insertBefore(label, item.lastElementChild);
    return item;
  }

  async function loadActivity() {
    status.hidden = true;
    try {
      const activity = await window.MentalWellAuth.request("/api/unfiltered/activity");
      content.replaceChildren(
        renderSection("My Posts", activity.posts, (post) => renderPost(post)),
        renderSection("My Comments", activity.comments, renderComment),
        renderSection("Saved Posts", activity.saved_posts, (post) => renderPost(post, "saved")),
        renderSection(
          "My Upvotes",
          activity.votes.filter((vote) => vote.vote_type === "up"),
          renderVote,
        ),
        renderSection(
          "My Downvotes",
          activity.votes.filter((vote) => vote.vote_type === "down"),
          renderVote,
        ),
      );
      showStatus("Your activity is private to your account.");
    } catch (error) {
      showStatus(error.message, "error");
    }
  }

  window.MentalWellAuth.ready.then(async () => {
    if (!window.MentalWellAuth.authenticated) {
      location.replace("auth.html?mode=login&return=activity.html");
      return;
    }
    await loadActivity();
  });
})();
