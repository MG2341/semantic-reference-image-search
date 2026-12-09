import { createGallery } from "./gallery.js";
import { createMultiChoiceFilter, createYearRangeFilter } from "./filters.js";
import { setupMultiChoiceFilter } from "./choice-filter-ui.js";
import { createArtworkViewer } from "./artwork-viewer.js";

const UI_TEXT = Object.freeze({
  pageTitle: "Semantic Reference Image Search",
  heading: "Find a visual reference.",
  description: "Search the painting you are looking for by describing the image you have in mind, or by uploading an existing image.",
  queryPlaceholder: "Describe an image...",
  chooseImage: "Choose image",
  search: "Search",
  lightMode: "Light mode",
  darkMode: "Dark mode",
  mediumFilter: "Medium",
  sourceFilter: "Reference source",
  selectAllFilterOptions: (name) => `Select all ${name} options`,
  loadingMediumOptions: "Loading medium options...",
  noMediumOptions: "No medium options are available.",
  mediumOptionsFailed: "Could not load medium options. Searches will not filter by medium.",
  loadingSourceOptions: "Loading reference sources...",
  noSourceOptions: "No reference sources are available.",
  sourceOptionsFailed: "Could not load reference sources. Searches will not filter by source.",
  yearFilter: "Year",
  yearFrom: "From year",
  yearTo: "To year",
  invalidYears: "Years must be whole numbers from 1 to 9999.",
  invalidYearOrder: "From year must not be later than to year.",
  fixYearFilter: "Please correct the year filter before searching.",
  retryFilterOptions: "Retry",
  examplesLabel: "Example searches",
  examplesPrompt: "Try:",
  stormySeaExample: "a stormy sea at night",
  blueDressExample: "portrait in a blue dress",
  forestPathExample: "a sunlit forest path",
  stillLifeExample: "still life with flowers and fruit",
  rainyCityExample: "a city street in the rain",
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
  noSourceSelected: "No matching images: select at least one reference source.",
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
const themeToggle = document.querySelector("#theme-toggle");
const queryInput = document.querySelector("#query");
const imageSearchButton = document.querySelector("#image-search-button");
const imageInput = document.querySelector("#image-input");
const yearFilterDetails = document.querySelector("#year-filter");
const yearFrom = document.querySelector("#year-from");
const yearTo = document.querySelector("#year-to");
const yearFilterStatus = document.querySelector("#year-filter-status");
const textWarmup = document.querySelector("#text-warmup");
const imageWarmup = document.querySelector("#image-warmup");
const selectedFile = document.querySelector("#selected-file");
const status = document.querySelector("#status");
const results = document.querySelector("#results");
const resultsGrid = document.querySelector("#results-grid");
const viewMore = document.querySelector("#view-more");
const randomGalleryButton = document.querySelector("#random-gallery");
const PAGE_SIZE = 24;

const artworkViewer = createArtworkViewer({
  dialog: document.querySelector("#artwork-dialog"),
  text: UI_TEXT,
});
const gallery = createGallery({
  container: resultsGrid,
  text: UI_TEXT,
  onOpenArtwork: artworkViewer.open,
});

document.querySelectorAll("[data-text]").forEach((element) => {
  element.textContent = UI_TEXT[element.dataset.text];
});
queryInput.placeholder = UI_TEXT.queryPlaceholder;
document.querySelector(".examples").setAttribute("aria-label", UI_TEXT.examplesLabel);
results.setAttribute("aria-label", UI_TEXT.resultsLabel);

themeToggle.addEventListener("click", () => {
  const lightMode = document.documentElement.dataset.theme !== "light";
  document.documentElement.dataset.theme = lightMode ? "light" : "dark";
  themeToggle.textContent = lightMode ? UI_TEXT.darkMode : UI_TEXT.lightMode;
});

let selectedImage = null;
let selectedImageUrl = null;
let textWarmupStarted = false;
let textSearchSucceeded = false;
let imageWarmupStarted = false;
let remainingResults = [];
let randomResults = false;
const seenRandomIds = new Set();
let searchGeneration = 0;
const mediumFilter = createMultiChoiceFilter("medium");
const sourceFilter = createMultiChoiceFilter("source_institution");
const yearFilter = createYearRangeFilter("year", "date_from", "date_to");
const mediumFilterUi = setupMultiChoiceFilter({
  filter: mediumFilter,
  root: document.querySelector("#medium-filter"),
  optionsUrl: "/api/filter-options?field=medium",
  text: {
    selectAll: UI_TEXT.selectAllFilterOptions(mediumFilter.name),
    loading: UI_TEXT.loadingMediumOptions,
    empty: UI_TEXT.noMediumOptions,
    failed: UI_TEXT.mediumOptionsFailed,
  },
});
const sourceFilterUi = setupMultiChoiceFilter({
  filter: sourceFilter,
  root: document.querySelector("#source-filter"),
  optionsUrl: "/api/filter-options?field=source_institution",
  text: {
    selectAll: UI_TEXT.selectAllFilterOptions("reference source"),
    loading: UI_TEXT.loadingSourceOptions,
    empty: UI_TEXT.noSourceOptions,
    failed: UI_TEXT.sourceOptionsFailed,
  },
});

function readYearFilter() {
  const from = yearFrom.value.trim();
  const to = yearTo.value.trim();
  if ((from && !/^\d+$/.test(from)) || (to && !/^\d+$/.test(to))) {
    yearFilterStatus.textContent = UI_TEXT.invalidYears;
    yearFilterDetails.open = true;
    return false;
  }
  const fromYear = from ? Number(from) : null;
  const toYear = to ? Number(to) : null;
  try {
    yearFilter.setValue({ from: fromYear, to: toYear });
  } catch (error) {
    if (!(error instanceof RangeError)) throw error;
    yearFilterStatus.textContent =
      fromYear !== null && toYear !== null && fromYear > toYear &&
      fromYear >= 1 && fromYear <= 9999 && toYear >= 1 && toYear <= 9999
        ? UI_TEXT.invalidYearOrder : UI_TEXT.invalidYears;
    yearFilterDetails.open = true;
    return false;
  }
  yearFilterStatus.textContent = "";
  return true;
}

function clearYearFilterStatus() {
  yearFilterStatus.textContent = "";
}

yearFrom.addEventListener("input", clearYearFilterStatus);
yearTo.addEventListener("input", clearYearFilterStatus);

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
  const generation = beginSearch();
  await Promise.all([mediumFilterUi.waitForOptions(), sourceFilterUi.waitForOptions()]);
  if (generation !== searchGeneration) return;
  if (!readYearFilter()) {
    status.textContent = UI_TEXT.fixYearFilter;
    return;
  }
  clearSelectedImage();
  queryInput.value = trimmedQuery;
  if (mediumFilter.matchesNothing) {
    status.textContent = UI_TEXT.noMediumSelected;
    return;
  }
  if (sourceFilter.matchesNothing) {
    status.textContent = UI_TEXT.noSourceSelected;
    return;
  }
  status.textContent = UI_TEXT.searching;
  try {
    const params = new URLSearchParams({
      q: trimmedQuery,
      k: String(PAGE_SIZE * 2),
    });
    mediumFilter.appendTo(params);
    sourceFilter.appendTo(params);
    yearFilter.appendTo(params);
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
  await Promise.all([mediumFilterUi.waitForOptions(), sourceFilterUi.waitForOptions()]);
  if (generation !== searchGeneration) return;
  if (!readYearFilter()) {
    status.textContent = UI_TEXT.fixYearFilter;
    return;
  }
  if (mediumFilter.matchesNothing) {
    status.textContent = UI_TEXT.noMediumSelected;
    return;
  }
  if (sourceFilter.matchesNothing) {
    status.textContent = UI_TEXT.noSourceSelected;
    return;
  }
  status.textContent = UI_TEXT.searchingByImage;
  const formData = new FormData();
  formData.append("file", file, file.name);
  try {
    const params = new URLSearchParams({ k: String(PAGE_SIZE * 2) });
    mediumFilter.appendTo(params);
    sourceFilter.appendTo(params);
    yearFilter.appendTo(params);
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

form.addEventListener("submit", (event) => {
  event.preventDefault();
  if (selectedImage && !queryInput.value.trim()) runImageSearch(selectedImage);
  else runSearch(queryInput.value);
});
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
