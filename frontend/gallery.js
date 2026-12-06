export function createGallery({ container, text, onOpenArtwork }) {
  let generation = 0;
  let activeColumns = 0;
  let scheduled = false;
  const cardColumns = new WeakMap();
  const pendingImages = new Set();

  function layout() {
    if (!container.clientWidth) return;
    const style = getComputedStyle(container);
    const columns = Number.parseInt(style.getPropertyValue("--gallery-columns"), 10);
    const gap = Number.parseFloat(style.columnGap);
    const width = (container.clientWidth - gap * (columns - 1)) / columns;
    const heights = Array(columns).fill(0);
    const columnsChanged = columns !== activeColumns;
    activeColumns = columns;
    for (const card of container.children) {
      let column = cardColumns.get(card);
      if (columnsChanged || column === undefined) {
        column = heights.indexOf(Math.min(...heights));
        cardColumns.set(card, column);
      }
      card.style.width = `${width}px`;
      card.style.left = `${column * (width + gap)}px`;
      card.style.top = `${heights[column]}px`;
      heights[column] += card.getBoundingClientRect().height + gap;
    }
    container.style.height = `${Math.max(0, ...heights) - (container.children.length ? gap : 0)}px`;
  }

  function scheduleLayout() {
    if (scheduled) return;
    scheduled = true;
    requestAnimationFrame(() => {
      scheduled = false;
      layout();
    });
  }

  const observer = new ResizeObserver(scheduleLayout);
  observer.observe(container);

  function loadUnknownImage(image, button, url, showFallback, showImage) {
    return new Promise((resolve) => {
      let ready = false;
      function resolveReady() {
        if (ready) return;
        ready = true;
        resolve();
      }
      function cleanup() {
        clearTimeout(timeout);
        pendingImages.delete(cancel);
        image.removeEventListener("load", onLoad);
        image.removeEventListener("error", onError);
      }
      function onLoad() {
        if (!image.naturalWidth || !image.naturalHeight) {
          onError();
          return;
        }
        // A displayed loading placeholder keeps its ratio to avoid moving other cards.
        if (!button.isConnected) {
          button.style.aspectRatio = `${image.naturalWidth} / ${image.naturalHeight}`;
        }
        showImage();
        cleanup();
        resolveReady();
      }
      function onError() {
        showFallback(text.thumbnailUnavailable);
        cleanup();
        resolveReady();
      }
      function cancel() {
        cleanup();
        image.removeAttribute("src");
        resolveReady();
      }
      const timeout = setTimeout(() => {
        showFallback(text.loadingThumbnail);
        resolveReady();
      }, 15000);
      pendingImages.add(cancel);
      image.addEventListener("load", onLoad);
      image.addEventListener("error", onError);
      image.src = url;
    });
  }

  async function appendPage(items) {
    const pageGeneration = generation;
    const cards = [];
    const imageLoads = [];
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
      const fallback = document.createElement("span");
      fallback.className = "thumbnail-unavailable";
      fallback.hidden = true;
      function showFallback(message = text.thumbnailUnavailable) {
        image.hidden = true;
        fallback.textContent = message;
        fallback.hidden = false;
        button.setAttribute(
          "aria-label",
          `${text.viewArtwork(artworkTitle)}. ${message}`
        );
      }
      function showImage() {
        image.hidden = false;
        fallback.hidden = true;
        button.setAttribute("aria-label", text.viewArtwork(artworkTitle));
      }
      const knownSize = Number.isFinite(item.thumbnail_width) && item.thumbnail_width > 0 &&
        Number.isFinite(item.thumbnail_height) && item.thumbnail_height > 0;
      if (knownSize) {
        button.style.aspectRatio = `${item.thumbnail_width} / ${item.thumbnail_height}`;
      }
      if (typeof item.thumbnail_url === "string" && item.thumbnail_url.trim()) {
        if (knownSize) {
          image.loading = "lazy";
          image.addEventListener("error", () => showFallback(), { once: true });
          image.src = item.thumbnail_url;
        } else {
          image.loading = "eager";
          imageLoads.push(loadUnknownImage(image, button, item.thumbnail_url, showFallback, showImage));
        }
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
      cards.push(card);
    }
    await Promise.all(imageLoads);
    if (pageGeneration !== generation) return null;
    for (const card of cards) {
      container.append(card);
      observer.observe(card);
    }
    layout();
    return firstButton;
  }

  return {
    appendPage,
    clear() {
      generation += 1;
      for (const cancel of pendingImages) cancel();
      for (const card of container.children) observer.unobserve(card);
      container.replaceChildren();
      container.style.height = "0px";
    },
    get count() {
      return container.childElementCount;
    },
  };
}
