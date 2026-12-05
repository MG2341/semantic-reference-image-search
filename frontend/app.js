    const UI_TEXT = Object.freeze({
      pageTitle: "Semantic Reference Image Search",
      heading: "Find a visual reference.",
      description: "Search the painting you are looking for by describing the image you have in mind, or by uploading an existing image.",
      queryPlaceholder: "Describe an image...",
      chooseImage: "Choose image",
      search: "Search",
      examplesLabel: "Example searches",
      examplesPrompt: "Try:",
      stormySeaExample: "a stormy sea at night",
      blueDressExample: "portrait in a blue dress",
      resultsLabel: "Search results",
      viewMore: "View more",
      preparingImageSearch: "Preparing image search...",
      imageWarmupFailed: "Image search could not be prepared; it will load when you search.",
      noResults: "No matching images found. Try a different description.",
      resultsCount: (count) => `${count} visual references`,
      defaultImageAlt: "Met collection artwork",
      untitled: "Untitled",
      museum: (name) => `Museum: ${name}`,
      unknownMuseum: "Unknown museum",
      unknownArtist: "Unknown artist",
      metadataSeparator: " · ",
      searching: "Searching the collection...",
      searchFailed: "Something went wrong while searching. Please try again.",
      searchingByImage: "Searching by image...",
      imageSearchFailed: "Something went wrong while searching by image. Please try again.",
      selectedImagePreview: (name) => `Selected image preview: ${name}`,
      selectedImage: (name) => `Selected image: ${name}. Click Search to continue.`,
    });
    document.title = UI_TEXT.pageTitle;

    const form = document.querySelector("#search-form");
    const queryInput = document.querySelector("#query");
    const imageSearchButton = document.querySelector("#image-search-button");
    const imageInput = document.querySelector("#image-input");
    const imageWarmup = document.querySelector("#image-warmup");
    const selectedFile = document.querySelector("#selected-file");
    const status = document.querySelector("#status");
    const results = document.querySelector("#results");
    const firstResults = document.querySelector("#first-results");
    const additionalResults = document.querySelector("#additional-results");
    const viewMore = document.querySelector("#view-more");
    const PAGE_SIZE = 50;
    document.querySelectorAll("[data-text]").forEach((element) => {
      element.textContent = UI_TEXT[element.dataset.text];
    });
    queryInput.placeholder = UI_TEXT.queryPlaceholder;
    document.querySelector(".examples").setAttribute("aria-label", UI_TEXT.examplesLabel);
    results.setAttribute("aria-label", UI_TEXT.resultsLabel);
    let selectedImage = null;
    let selectedImageUrl = null;
    let imageWarmupStarted = false;
    let remainingResults = [];
    let searchGeneration = 0;

    function warmupImageSearch() {
      if (imageWarmupStarted) return;
      imageWarmupStarted = true;
      imageWarmup.textContent = UI_TEXT.preparingImageSearch;
      fetch("/api/warmup-image", { method: "POST" })
        .then((response) => {
          if (!response.ok) throw new Error("Image search warmup failed");
          imageWarmup.textContent = "";
        })
        .catch((error) => {
          console.error("Image search warmup failed:", error);
          imageWarmup.textContent = UI_TEXT.imageWarmupFailed;
        });
    }

    function clearSelectedImage() {
      selectedImage = null;
    if (selectedImageUrl) {
      URL.revokeObjectURL(selectedImageUrl);
      selectedImageUrl = null;
    }
      imageInput.value = "";
    selectedFile.replaceChildren();
    }

    function yearFromDate(date) {
      const match = date && date.match(/\b\d{4}\b/);
      return match ? match[0] : "";
    }

    function appendResults(items, container) {
      for (const item of items) {
        const card = document.createElement("article");
        card.className = "card";

        const link = document.createElement("a");
        link.href = item.met_page_url || "#";
        link.target = "_blank";
        link.rel = "noopener noreferrer";

        const image = document.createElement("img");
        image.src = item.thumbnail_url;
        image.alt = item.title || UI_TEXT.defaultImageAlt;
        image.loading = "lazy";

        const info = document.createElement("div");
        info.className = "card-info";

        const title = document.createElement("h2");
        title.className = "card-title";
        title.textContent = item.title || UI_TEXT.untitled;

        const meta = document.createElement("div");
        meta.className = "card-meta";
        meta.textContent = [
          item.museum ? UI_TEXT.museum(item.museum) : UI_TEXT.unknownMuseum,
          item.artist || UI_TEXT.unknownArtist,
          yearFromDate(item.date),
          item.object_name,
          item.medium,
          item.dimensions,
        ]
          .filter(Boolean)
          .join(UI_TEXT.metadataSeparator);

        info.append(title, meta);
        link.append(image, info);
        card.append(link);
        container.append(card);
      }
    }

    function showResults(items) {
      remainingResults = items.slice(PAGE_SIZE);
      viewMore.hidden = remainingResults.length === 0;
      if (items.length === 0) {
        status.textContent = UI_TEXT.noResults;
        return;
      }

      appendResults(items.slice(0, PAGE_SIZE), firstResults);
      status.textContent = UI_TEXT.resultsCount(firstResults.childElementCount);
    }

    function beginSearch() {
      searchGeneration += 1;
      remainingResults = [];
      viewMore.hidden = true;
      firstResults.replaceChildren();
      additionalResults.replaceChildren();
      return searchGeneration;
    }

    async function runSearch(query) {
      const trimmedQuery = query.trim();
      if (!trimmedQuery) return;

      clearSelectedImage();
      queryInput.value = trimmedQuery;
      const generation = beginSearch();
      status.textContent = UI_TEXT.searching;

      try {
        const response = await fetch(`/search?q=${encodeURIComponent(trimmedQuery)}&k=${PAGE_SIZE * 2}`);
        if (!response.ok) {
          throw new Error("Search request failed");
        }
        const items = await response.json();
        if (generation === searchGeneration) showResults(items);
      } catch (error) {
        if (generation === searchGeneration) status.textContent = UI_TEXT.searchFailed;
      }
    }

    async function runImageSearch(file) {
      const generation = beginSearch();
      status.textContent = UI_TEXT.searchingByImage;

      const formData = new FormData();
      formData.append("file", file, file.name);

      try {
        const response = await fetch(`/search/image?k=${PAGE_SIZE * 2}`, {
          method: "POST",
          body: formData,
        });
        if (!response.ok) {
          throw new Error("Image search request failed");
        }
        const items = await response.json();
        if (generation === searchGeneration) showResults(items);
      } catch (error) {
        if (generation === searchGeneration) status.textContent = UI_TEXT.imageSearchFailed;
      }
    }

    viewMore.addEventListener("click", () => {
      appendResults(remainingResults, additionalResults);
      remainingResults = [];
      viewMore.hidden = true;
      status.textContent = UI_TEXT.resultsCount(
        firstResults.childElementCount + additionalResults.childElementCount
      );
    });

    form.addEventListener("submit", (event) => {
      event.preventDefault();
      if (selectedImage && !queryInput.value.trim()) {
        runImageSearch(selectedImage);
      } else {
        runSearch(queryInput.value);
      }
    });

    imageSearchButton.addEventListener("click", () => {
      warmupImageSearch();
      imageInput.click();
    });
    imageInput.addEventListener("click", warmupImageSearch);
    imageInput.addEventListener("change", () => {
      const [file] = imageInput.files;
      if (file) {
        queryInput.value = "";
        selectedImage = file;
        if (selectedImageUrl) {
          URL.revokeObjectURL(selectedImageUrl);
        }
        selectedImageUrl = URL.createObjectURL(file);

        const preview = document.createElement("img");
        preview.src = selectedImageUrl;
        preview.alt = UI_TEXT.selectedImagePreview(file.name);

        const label = document.createElement("span");
        label.textContent = UI_TEXT.selectedImage(file.name);

        selectedFile.replaceChildren(preview, label);
      }
    });
    queryInput.addEventListener("input", () => {
      if (queryInput.value.trim() && selectedImage) clearSelectedImage();
    });

    document.querySelectorAll(".example").forEach((button) => {
      button.dataset.query = UI_TEXT[button.dataset.text];
      button.addEventListener("click", () => runSearch(button.dataset.query));
    });
