import { createGallery } from "./gallery.js";
import { createMultiChoiceFilter } from "./filters.js";

const UI_TEXT = Object.freeze({
  pageTitle: "Semantic Reference Image Search",
  heading: "Find a visual reference.",
  description: "Search the painting you are looking for by describing the image you have in mind, or by uploading an existing image.",
  queryPlaceholder: "Describe an image...",
  chooseImage: "Choose image",
  search: "Search",
  mediumFilter: "Medium",
  mediumSelectionCount: (count, total) =>
    total === 0 || count === total ? "" : ` (${count} selected)`,
  loadingMediumOptions: "Loading medium options...",
  noMediumOptions: "No medium options are available.",
  mediumOptionsFailed: "Could not load medium options. Searches will not filter by medium.",
  retryFilterOptions: "Retry",
  examplesLabel: "Example searches",
  examplesPrompt: "Try:",
  stormySeaExample: "a stormy sea at night",
  blueDressExample: "portrait in a blue dress",
  resultsLabel: "Visual references",
  viewMore: "View more",
  randomGallery: "Random gallery",
  loadingRandom: "Finding random images...",
  randomFailed: "Could not load random images. Please try again.",
  randomExhausted: "You have seen all available random images during this visit.",
  randomEmpty: "No images are available for the random gallery.",
  loadingThumbnails: "Loading thumbnails...",
  galleryFailed: "Could not display the gallery. Please try again.",
  preparingTextSearch: "Preparing text search...",
  textWarmupFailed: "Text search could not be prepared; it will load when you search.",
  preparingImageSearch: "Preparing image search...",
  imageWarmupFailed: "Image search could not be prepared; it will load when you search.",
  noResults: "No matching images found. Try a different description.",
  noMediumSelected: "No matching images: select at least one medium.",
  resultsCount: (count) => `${count} visual references`,
  defaultImageAlt: "Met collection artwork",
  thumbnailUnavailable: "Thumbnail unavailable",
  untitled: "Untitled",
  viewArtwork: (title) => `View artwork: ${title}`,
  closeViewer: "Close",
  zoomControls: "Image zoom",
  zoomOut: "Zoom out",
  zoomIn: "Zoom in",
  resetZoom: "Reset zoom",
  zoomLevel: (percent) => `Zoom: ${percent}%`,
  imageViewport: "Artwork image, scroll when zoomed",
  originalPage: "View original page",
  loadingArtwork: "Loading image...",
  loadingThumbnail: "Loading thumbnail...",
  showingThumbnail: "The image could not be loaded. Showing the thumbnail instead.",
  artworkLoadFailed: "The image could not be loaded.",
  artistLabel: "Artist",
  dateLabel: "Date",
  museumLabel: "Museum",
  objectNameLabel: "Object type",
  mediumLabel: "Medium",
  dimensionsLabel: "Dimensions",
  heightLabel: "Height",
  widthLabel: "Width",
  creditLineLabel: "Credit",
  departmentLabel: "Department",
  classificationLabel: "Classification",
  cultureLabel: "Culture",
  periodLabel: "Period",
  dynastyLabel: "Dynasty",
  reignLabel: "Reign",
  countryLabel: "Country",
  accessionNumberLabel: "Accession number",
  publicDomainLabel: "Public domain",
  yes: "Yes",
  no: "No",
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
const mediumFilterDetails = document.querySelector("#medium-filter");
const mediumOptions = document.querySelector("#medium-options");
const mediumSelectionCount = document.querySelector("#medium-selection-count");
const mediumFilterStatus = document.querySelector("#medium-filter-status");
const mediumFilterRetry = document.querySelector("#medium-filter-retry");
const textWarmup = document.querySelector("#text-warmup");
const imageWarmup = document.querySelector("#image-warmup");
const selectedFile = document.querySelector("#selected-file");
const status = document.querySelector("#status");
const results = document.querySelector("#results");
const resultsGrid = document.querySelector("#results-grid");
const viewMore = document.querySelector("#view-more");
const randomGalleryButton = document.querySelector("#random-gallery");
const artworkDialog = document.querySelector("#artwork-dialog");
const artworkImage = document.querySelector("#artwork-image");
const artworkImageViewport = document.querySelector("#artwork-image-viewport");
const artworkImageStatus = document.querySelector("#artwork-image-status");
const artworkTitle = document.querySelector("#artwork-title");
const artworkMetadata = document.querySelector("#artwork-metadata");
const artworkSource = document.querySelector("#artwork-source");
const closeArtwork = document.querySelector("#close-artwork");
const zoomControls = document.querySelector("#artwork-zoom-controls");
const zoomOut = document.querySelector("#artwork-zoom-out");
const zoomIn = document.querySelector("#artwork-zoom-in");
const zoomReset = document.querySelector("#artwork-zoom-reset");
const zoomLevel = document.querySelector("#artwork-zoom-level");
const PAGE_SIZE = 50;
const MIN_ZOOM = 50;
const MAX_ZOOM = 300;
const ZOOM_STEP = 25;

const gallery = createGallery({
  container: resultsGrid,
  text: UI_TEXT,
  onOpenArtwork: showArtwork,
});

document.querySelectorAll("[data-text]").forEach((element) => {
  element.textContent = UI_TEXT[element.dataset.text];
});
queryInput.placeholder = UI_TEXT.queryPlaceholder;
document.querySelector(".examples").setAttribute("aria-label", UI_TEXT.examplesLabel);
results.setAttribute("aria-label", UI_TEXT.resultsLabel);
zoomControls.setAttribute("aria-label", UI_TEXT.zoomControls);
artworkImageViewport.setAttribute("aria-label", UI_TEXT.imageViewport);

let selectedImage = null;
let selectedImageUrl = null;
let textWarmupStarted = false;
let textSearchSucceeded = false;
let imageWarmupStarted = false;
let remainingResults = [];
let randomResults = false;
const seenRandomIds = new Set();
let searchGeneration = 0;
let artworkGeneration = 0;
let artworkZoom = 100;
const mediumFilter = createMultiChoiceFilter("medium");
let mediumOptionsLoaded = false;
let mediumOptionsLoading = false;

async function loadMediumOptions() {
  if (mediumOptionsLoaded || mediumOptionsLoading) return;
  mediumOptionsLoading = true;
  mediumFilterRetry.hidden = true;
  mediumFilterStatus.textContent = UI_TEXT.loadingMediumOptions;
  try {
    const response = await fetch("/api/filter-options?field=medium");
    if (!response.ok) throw new Error("Medium options request failed");
    const options = await response.json();
    if (!Array.isArray(options) ||
        options.some((option) => typeof option !== "string" || !option.trim())) {
      throw new Error("Invalid medium options response");
    }
    mediumFilter.setOptions(options);
    const labels = document.createDocumentFragment();
    const labelsCount = mediumFilter.value.length;
    for (const option of mediumFilter.value) {
      const label = document.createElement("label");
      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.value = option;
      checkbox.checked = true;
      checkbox.addEventListener("change", () => {
        const selected = mediumFilter.value.filter((value) => value !== option);
        if (checkbox.checked) selected.push(option);
        mediumFilter.setValue(selected);
        mediumSelectionCount.textContent =
          UI_TEXT.mediumSelectionCount(mediumFilter.value.length, labelsCount);
      });
      label.append(checkbox, document.createTextNode(option));
      labels.append(label);
    }
    mediumOptions.replaceChildren(labels);
    mediumOptionsLoaded = true;
    mediumFilterStatus.textContent = options.length ? "" : UI_TEXT.noMediumOptions;
  } catch (error) {
    console.error("Medium options failed:", error);
    mediumFilterStatus.textContent = UI_TEXT.mediumOptionsFailed;
    mediumFilterRetry.hidden = false;
  } finally {
    mediumOptionsLoading = false;
  }
}

function warmupTextSearch() {
  if (textWarmupStarted) return;
  textWarmupStarted = true;
  textWarmup.textContent = UI_TEXT.preparingTextSearch;
  fetch("/api/warmup-text", { method: "POST" })
    .then((response) => {
      if (!response.ok) throw new Error("Text search warmup failed");
      textWarmup.textContent = "";
    })
    .catch((error) => {
      console.error("Text search warmup failed:", error);
      if (!textSearchSucceeded) textWarmup.textContent = UI_TEXT.textWarmupFailed;
    });
}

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

function httpUrl(value) {
  if (typeof value !== "string" || !value.trim()) return null;
  try {
    const url = new URL(value);
    return url.protocol === "https:" || url.protocol === "http:" ? url.href : null;
  } catch (error) {
    if (error instanceof TypeError) return null;
    throw error;
  }
}

function updateArtworkZoom() {
  const ready = !artworkImage.hidden && artworkImage.naturalWidth > 0;
  zoomLevel.textContent = UI_TEXT.zoomLevel(artworkZoom);
  zoomOut.disabled = !ready || artworkZoom <= MIN_ZOOM;
  zoomIn.disabled = !ready || artworkZoom >= MAX_ZOOM;
  zoomReset.disabled = !ready || artworkZoom === 100;
  if (!ready) return;

  const fitWidth = Math.min(
    artworkImage.naturalWidth,
    artworkImageViewport.clientWidth,
    artworkImage.naturalWidth * window.innerHeight * 0.65 / artworkImage.naturalHeight
  );
  artworkImage.style.width = `${fitWidth * artworkZoom / 100}px`;
  artworkImage.style.maxWidth = "none";
  artworkImage.style.maxHeight = "none";
}

function showArtwork(item) {
  const generation = ++artworkGeneration;
  artworkZoom = 100;
  const title = item.title || UI_TEXT.untitled;
  artworkTitle.textContent = title;
  artworkMetadata.replaceChildren();
  const details = [
    [UI_TEXT.artistLabel, item.artist],
    [UI_TEXT.dateLabel, item.date],
    [UI_TEXT.museumLabel, item.museum],
    [UI_TEXT.objectNameLabel, item.object_name],
    [UI_TEXT.mediumLabel, item.medium],
    [UI_TEXT.dimensionsLabel, item.dimensions],
    [UI_TEXT.heightLabel, item.height],
    [UI_TEXT.widthLabel, item.width],
    [UI_TEXT.creditLineLabel, item.credit_line],
    [UI_TEXT.departmentLabel, item.department],
    [UI_TEXT.classificationLabel, item.classification],
    [UI_TEXT.cultureLabel, item.culture],
    [UI_TEXT.periodLabel, item.period],
    [UI_TEXT.dynastyLabel, item.dynasty],
    [UI_TEXT.reignLabel, item.reign],
    [UI_TEXT.countryLabel, item.country],
    [UI_TEXT.accessionNumberLabel, item.accession_number],
    [UI_TEXT.publicDomainLabel, item.is_public_domain == null
      ? null : item.is_public_domain ? UI_TEXT.yes : UI_TEXT.no],
  ];
  for (const [label, value] of details) {
    if (value == null || value === "") continue;
    const term = document.createElement("dt");
    const description = document.createElement("dd");
    term.textContent = label;
    description.textContent = value;
    artworkMetadata.append(term, description);
  }

  const sourceUrl = httpUrl(item.met_page_url);
  artworkSource.hidden = !sourceUrl;
  if (sourceUrl) artworkSource.href = sourceUrl;
  else artworkSource.removeAttribute("href");

  artworkImage.onload = null;
  artworkImage.onerror = null;
  artworkImage.removeAttribute("src");
  artworkImage.hidden = true;
  artworkImage.style.width = "";
  artworkImage.style.maxWidth = "";
  artworkImage.style.maxHeight = "";
  artworkImageViewport.scrollTo(0, 0);
  updateArtworkZoom();
  artworkImage.alt = title;
  const imageUrl = httpUrl(item.image_url);
  const thumbnailUrl = httpUrl(item.thumbnail_url);
  let showingThumbnail = !imageUrl && !!thumbnailUrl;
  artworkImageStatus.textContent = showingThumbnail
    ? UI_TEXT.loadingThumbnail : UI_TEXT.loadingArtwork;
  artworkImage.onload = () => {
    if (generation !== artworkGeneration) return;
    artworkImage.hidden = false;
    updateArtworkZoom();
    artworkImageStatus.textContent = showingThumbnail ? UI_TEXT.showingThumbnail : "";
  };
  artworkImage.onerror = () => {
    if (generation !== artworkGeneration) return;
    artworkImage.hidden = true;
    if (!showingThumbnail && thumbnailUrl && thumbnailUrl !== imageUrl) {
      showingThumbnail = true;
      artworkImageStatus.textContent = UI_TEXT.loadingThumbnail;
      artworkImage.src = thumbnailUrl;
    } else {
      artworkImageStatus.textContent = UI_TEXT.artworkLoadFailed;
    }
  };
  if (imageUrl) artworkImage.src = imageUrl;
  else if (thumbnailUrl) artworkImage.src = thumbnailUrl;
  else artworkImageStatus.textContent = UI_TEXT.artworkLoadFailed;
  artworkDialog.showModal();
}

async function showResults(items, isRandom, generation) {
  if (items.length === 0) {
    status.textContent = isRandom
      ? (seenRandomIds.size ? UI_TEXT.randomExhausted : UI_TEXT.randomEmpty)
      : UI_TEXT.noResults;
    return;
  }
  const firstPage = items.slice(0, PAGE_SIZE);
  status.textContent = UI_TEXT.loadingThumbnails;
  await gallery.appendPage(firstPage);
  if (generation !== searchGeneration) return;
  randomResults = isRandom;
  remainingResults = items.slice(PAGE_SIZE);
  viewMore.hidden = remainingResults.length === 0;
  if (isRandom) firstPage.forEach((item) => seenRandomIds.add(item.id));
  status.textContent = UI_TEXT.resultsCount(gallery.count);
}

function beginSearch() {
  searchGeneration += 1;
  remainingResults = [];
  randomResults = false;
  viewMore.hidden = true;
  viewMore.disabled = false;
  gallery.clear();
  return searchGeneration;
}

async function loadRandomGallery() {
  const generation = beginSearch();
  status.textContent = UI_TEXT.loadingRandom;
  try {
    const response = await fetch(`/gallery/random?k=${PAGE_SIZE * 2}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ exclude_ids: [...seenRandomIds] }),
    });
    if (!response.ok) throw new Error("Random gallery request failed");
    const items = await response.json();
    if (generation === searchGeneration) await showResults(items, true, generation);
  } catch (error) {
    if (generation === searchGeneration) {
      console.error("Random gallery failed:", error);
      status.textContent = UI_TEXT.randomFailed;
    }
  }
}

async function runSearch(query) {
  const trimmedQuery = query.trim();
  if (!trimmedQuery) return;
  clearSelectedImage();
  queryInput.value = trimmedQuery;
  const generation = beginSearch();
  if (mediumFilter.matchesNothing) {
    status.textContent = UI_TEXT.noMediumSelected;
    return;
  }
  status.textContent = UI_TEXT.searching;
  try {
    const params = new URLSearchParams({
      q: trimmedQuery,
      k: String(PAGE_SIZE * 2),
    });
    mediumFilter.appendTo(params);
    const response = await fetch(`/search?${params}`);
    if (!response.ok) throw new Error("Search request failed");
    const items = await response.json();
    if (generation === searchGeneration) await showResults(items, false, generation);
    textSearchSucceeded = true;
    textWarmup.textContent = "";
  } catch (error) {
    if (generation === searchGeneration) status.textContent = UI_TEXT.searchFailed;
  }
}

async function runImageSearch(file) {
  const generation = beginSearch();
  if (mediumFilter.matchesNothing) {
    status.textContent = UI_TEXT.noMediumSelected;
    return;
  }
  status.textContent = UI_TEXT.searchingByImage;
  const formData = new FormData();
  formData.append("file", file, file.name);
  try {
    const params = new URLSearchParams({ k: String(PAGE_SIZE * 2) });
    mediumFilter.appendTo(params);
    const response = await fetch(`/search/image?${params}`, {
      method: "POST",
      body: formData,
    });
    if (!response.ok) throw new Error("Image search request failed");
    const items = await response.json();
    if (generation === searchGeneration) await showResults(items, false, generation);
  } catch (error) {
    if (generation === searchGeneration) status.textContent = UI_TEXT.imageSearchFailed;
  }
}

viewMore.addEventListener("click", async (event) => {
  const generation = searchGeneration;
  const page = remainingResults;
  viewMore.disabled = true;
  status.textContent = UI_TEXT.loadingThumbnails;
  try {
    const firstNewCard = await gallery.appendPage(page);
    if (generation !== searchGeneration) return;
    if (randomResults) page.forEach((item) => seenRandomIds.add(item.id));
    remainingResults = [];
    viewMore.hidden = true;
    status.textContent = UI_TEXT.resultsCount(gallery.count);
    if (event.detail === 0 && firstNewCard) firstNewCard.focus();
  } catch (error) {
    if (generation === searchGeneration) {
      console.error("Gallery append failed:", error);
      status.textContent = UI_TEXT.galleryFailed;
    }
  } finally {
    if (generation === searchGeneration) viewMore.disabled = false;
  }
});

randomGalleryButton.addEventListener("click", loadRandomGallery);
zoomOut.addEventListener("click", () => {
  artworkZoom = Math.max(MIN_ZOOM, artworkZoom - ZOOM_STEP);
  updateArtworkZoom();
});
zoomIn.addEventListener("click", () => {
  artworkZoom = Math.min(MAX_ZOOM, artworkZoom + ZOOM_STEP);
  updateArtworkZoom();
});
zoomReset.addEventListener("click", () => {
  artworkZoom = 100;
  updateArtworkZoom();
});
window.addEventListener("resize", () => {
  if (artworkDialog.open) updateArtworkZoom();
});

closeArtwork.addEventListener("click", () => artworkDialog.close());
artworkDialog.addEventListener("click", (event) => {
  if (event.target !== artworkDialog) return;
  const bounds = artworkDialog.getBoundingClientRect();
  if (event.clientX < bounds.left || event.clientX >= bounds.right ||
      event.clientY < bounds.top || event.clientY >= bounds.bottom) {
    artworkDialog.close();
  }
});
artworkDialog.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    event.preventDefault();
    artworkDialog.close();
  }
});
artworkDialog.addEventListener("close", () => {
  if (artworkDialog.open) return;
  artworkGeneration += 1;
  artworkImage.onload = null;
  artworkImage.onerror = null;
  artworkImage.removeAttribute("src");
});

form.addEventListener("submit", (event) => {
  event.preventDefault();
  if (selectedImage && !queryInput.value.trim()) runImageSearch(selectedImage);
  else runSearch(queryInput.value);
});
mediumFilterDetails.addEventListener("toggle", () => {
  if (mediumFilterDetails.open) loadMediumOptions();
});
mediumFilterRetry.addEventListener("click", loadMediumOptions);
imageSearchButton.addEventListener("click", () => {
  warmupImageSearch();
  imageInput.click();
});
imageInput.addEventListener("click", warmupImageSearch);
imageInput.addEventListener("change", () => {
  const [file] = imageInput.files;
  if (!file) return;
  queryInput.value = "";
  selectedImage = file;
  if (selectedImageUrl) URL.revokeObjectURL(selectedImageUrl);
  selectedImageUrl = URL.createObjectURL(file);
  const preview = document.createElement("img");
  const previewUrl = new URL(selectedImageUrl);
  if (previewUrl.protocol !== "blob:") return;
  preview.src = previewUrl.href;
  preview.alt = UI_TEXT.selectedImagePreview(file.name);
  const label = document.createElement("span");
  label.textContent = UI_TEXT.selectedImage(file.name);
  selectedFile.replaceChildren(preview, label);
});
queryInput.addEventListener("focus", warmupTextSearch);
queryInput.addEventListener("input", () => {
  warmupTextSearch();
  if (queryInput.value.trim() && selectedImage) clearSelectedImage();
});
document.querySelectorAll(".example").forEach((button) => {
  button.dataset.query = UI_TEXT[button.dataset.text];
  button.addEventListener("click", () => runSearch(button.dataset.query));
});
loadRandomGallery();
