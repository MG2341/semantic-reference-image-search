export function createGallery({ container, text, onOpenArtwork }) {
  function appendPage(items) {
    let firstButton = null;
    for (const item of items) {
      const card = document.createElement("article");
      card.className = "card";

      const artworkTitle = item.title || text.untitled;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "card-open";
      button.setAttribute("aria-label", text.viewArtwork(artworkTitle));
      button.addEventListener("click", () => onOpenArtwork(item));
      firstButton ??= button;

      const image = document.createElement("img");
      image.alt = item.title || text.defaultImageAlt;
      image.loading = "lazy";

      const fallback = document.createElement("span");
      fallback.className = "thumbnail-unavailable";
      fallback.hidden = true;
      function showFallback() {
        image.hidden = true;
        fallback.textContent = text.thumbnailUnavailable;
        fallback.hidden = false;
        button.setAttribute(
          "aria-label",
          `${text.viewArtwork(artworkTitle)}. ${text.thumbnailUnavailable}`
        );
      }
      image.addEventListener("error", showFallback, { once: true });
      if (typeof item.thumbnail_url === "string" && item.thumbnail_url.trim()) {
        image.src = item.thumbnail_url;
      } else {
        showFallback();
      }

      const info = document.createElement("div");
      info.className = "card-info";
      const title = document.createElement("h2");
      title.className = "card-title";
      title.textContent = artworkTitle;
      info.append(title);
      button.append(image, fallback);
      card.append(button, info);
      container.append(card);
    }
    return firstButton;
  }

  return {
    appendPage,
    clear() {
      container.replaceChildren();
    },
    get count() {
      return container.childElementCount;
    },
  };
}
