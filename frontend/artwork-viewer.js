import {
  AnalysisPanel,
  ImageRenderer,
  createDefaultFilterRegistry,
} from "./analysis/index.js";

const MIN_ZOOM = 50;
const MAX_ZOOM = 300;
const ZOOM_STEP = 25;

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

function imageProxyUrl(imageUrl) {
  return `/api/image-proxy?url=${encodeURIComponent(imageUrl)}`;
}

/** Only same-origin images can be uploaded to WebGL, so only they can be filtered. */
function isSameOrigin(src) {
  try {
    return new URL(src, window.location.href).origin === window.location.origin;
  } catch (error) {
    if (error instanceof TypeError) return false;
    throw error;
  }
}

export function createArtworkViewer({ dialog, text }) {
  const artworkImage = dialog.querySelector("#artwork-image");
  const artworkCanvas = dialog.querySelector("#artwork-image-canvas");
  const artworkImageViewport = dialog.querySelector("#artwork-image-viewport");
  const artworkImageStatus = dialog.querySelector("#artwork-image-status");
  const artworkAnalysis = dialog.querySelector("#artwork-analysis");
  const artworkTitle = dialog.querySelector("#artwork-title");
  const artworkMetadata = dialog.querySelector("#artwork-metadata");
  const artworkSource = dialog.querySelector("#artwork-source");
  const closeArtwork = dialog.querySelector("#close-artwork");
  const zoomControls = dialog.querySelector("#artwork-zoom-controls");
  const zoomOut = dialog.querySelector("#artwork-zoom-out");
  const zoomIn = dialog.querySelector("#artwork-zoom-in");
  const zoomReset = dialog.querySelector("#artwork-zoom-reset");
  const zoomLevel = dialog.querySelector("#artwork-zoom-level");
  zoomControls.setAttribute("aria-label", text.zoomControls);
  artworkImageViewport.setAttribute("aria-label", text.imageViewport);
  let artworkGeneration = 0;
  let artworkZoom = 100;
  let pipeline = null;
  let analysisPanel = null;
  let filterFrame = 0;

  const filterRegistry = createDefaultFilterRegistry();
  let renderer = null;
  try {
    renderer = new ImageRenderer({ displayCanvas: artworkCanvas });
  } catch (error) {
    console.error("Could not start the image renderer:", error);
    renderer = null;
  }

  function updateArtworkZoom() {
    const ready = !artworkImage.hidden && artworkImage.naturalWidth > 0;
    zoomLevel.textContent = text.zoomLevel(artworkZoom);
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

  function cancelFilterRender() {
    if (filterFrame) cancelAnimationFrame(filterFrame);
    filterFrame = 0;
  }

  function renderFilters() {
    cancelFilterRender();
    if (!renderer || !renderer.ready || !pipeline) return;
    filterFrame = requestAnimationFrame(() => {
      filterFrame = 0;
      if (!renderer || !renderer.ready || !pipeline) return;
      if (pipeline.isNeutral) {
        artworkCanvas.hidden = true;
        return;
      }
      try {
        renderer.render(pipeline);
        artworkCanvas.hidden = false;
      } catch (error) {
        console.error("Image filter rendering failed:", error);
        artworkCanvas.hidden = true;
      }
    });
  }

  function stopAnalysis() {
    cancelFilterRender();
    artworkCanvas.hidden = true;
    if (analysisPanel) {
      analysisPanel.destroy();
      analysisPanel = null;
    }
    pipeline = null;
    if (renderer) renderer.dispose();
  }

  function startAnalysis() {
    stopAnalysis();
    pipeline = filterRegistry.createPipeline();
    analysisPanel = new AnalysisPanel({
      mount: artworkAnalysis,
      pipeline,
      text,
      onChange: renderFilters,
    });
    analysisPanel.open();
    analysisPanel.setEnabled(false, text.loadingArtwork);
  }

  async function prepareFilters(generation, attempt) {
    const panel = analysisPanel;
    if (!panel) return;
    if (!attempt.filterable || !renderer || !renderer.supported) {
      panel.setEnabled(false, text.adjustmentsUnavailable);
      return;
    }
    try {
      await renderer.load(artworkImage);
    } catch (error) {
      console.error("Could not prepare the image for adjustments:", error);
      if (generation !== artworkGeneration || panel !== analysisPanel) return;
      panel.setEnabled(false, text.adjustmentsUnavailable);
      return;
    }
    if (generation !== artworkGeneration || panel !== analysisPanel) return;
    panel.setEnabled(true);
    panel.refresh();
    renderFilters();
  }

  function showArtwork(item) {
    const generation = ++artworkGeneration;
    artworkZoom = 100;
    const title = item.title || text.untitled;
    artworkTitle.textContent = title;
    artworkMetadata.replaceChildren();
    const details = [
      [text.artistLabel, item.artist],
      [text.dateLabel, item.date],
      [text.museumLabel, item.museum],
      [text.objectNameLabel, item.object_name],
      [text.mediumLabel, item.medium],
      [text.dimensionsLabel, item.dimensions],
      [text.heightLabel, item.height],
      [text.widthLabel, item.width],
      [text.creditLineLabel, item.credit_line],
      [text.departmentLabel, item.department],
      [text.classificationLabel, item.classification],
      [text.cultureLabel, item.culture],
      [text.periodLabel, item.period],
      [text.dynastyLabel, item.dynasty],
      [text.reignLabel, item.reign],
      [text.countryLabel, item.country],
      [text.accessionNumberLabel, item.accession_number],
      [text.publicDomainLabel, item.is_public_domain == null
        ? null : item.is_public_domain ? text.yes : text.no],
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
    startAnalysis();
    const imageUrl = httpUrl(item.image_url);
    const thumbnailUrl = httpUrl(item.thumbnail_url);
    const proxySrc = imageUrl ? imageProxyUrl(imageUrl) : null;
    const attempts = [];
    if (imageUrl) {
      attempts.push({
        src: proxySrc,
        loading: text.loadingArtwork,
        ready: "",
        filterable: isSameOrigin(proxySrc),
      });
      attempts.push({
        src: imageUrl,
        loading: text.loadingArtwork,
        ready: "",
        filterable: isSameOrigin(imageUrl),
      });
    }
    if (thumbnailUrl && thumbnailUrl !== imageUrl) {
      attempts.push({
        src: thumbnailUrl,
        loading: text.loadingThumbnail,
        ready: text.showingThumbnail,
        filterable: isSameOrigin(thumbnailUrl),
      });
    }
    let attemptIndex = 0;
    function loadAttempt() {
      const attempt = attempts[attemptIndex];
      if (!attempt) {
        artworkImage.hidden = true;
        artworkImageStatus.textContent = text.artworkLoadFailed;
        if (analysisPanel) analysisPanel.setEnabled(false, text.adjustmentsUnavailable);
        return;
      }
      artworkImageStatus.textContent = attempt.loading;
      artworkImage.onload = () => {
        if (generation !== artworkGeneration) return;
        artworkImage.hidden = false;
        updateArtworkZoom();
        artworkImageStatus.textContent = attempt.ready;
        prepareFilters(generation, attempt);
      };
      artworkImage.onerror = () => {
        if (generation !== artworkGeneration) return;
        artworkImage.hidden = true;
        attemptIndex += 1;
        loadAttempt();
      };
      artworkImage.src = attempt.src;
    }
    loadAttempt();
    dialog.showModal();
  }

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
    if (dialog.open) updateArtworkZoom();
  });
  closeArtwork.addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", (event) => {
    if (event.target !== dialog) return;
    const bounds = dialog.getBoundingClientRect();
    if (event.clientX < bounds.left || event.clientX >= bounds.right ||
        event.clientY < bounds.top || event.clientY >= bounds.bottom) {
      dialog.close();
    }
  });
  dialog.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      event.preventDefault();
      dialog.close();
    }
  });
  dialog.addEventListener("close", () => {
    if (dialog.open) return;
    artworkGeneration += 1;
    artworkImage.onload = null;
    artworkImage.onerror = null;
    artworkImage.removeAttribute("src");
    stopAnalysis();
  });

  return { open: showArtwork };
}
