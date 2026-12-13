/**
 * Public surface of the image analysis framework.
 *
 * Import from here so callers depend on this barrel instead of individual
 * files. The histogram is still a contract; the display renderer, panel, and
 * exposure filter are implemented.
 */

export { ImageFilter } from "./pipeline/image-filter.js";
export { FILTER_STAGES } from "./pipeline/filter-stages.js";
export { FilterPipeline } from "./pipeline/filter-pipeline.js";
export { FilterRegistry } from "./pipeline/filter-registry.js";
export {
  ImageRenderer,
  DEFAULT_ANALYSIS_SIZE,
  DEFAULT_MAX_DISPLAY_SIZE,
} from "./rendering/image-renderer.js";
export { NotImplementedError } from "./not-implemented.js";
export { Histogram, DEFAULT_BIN_COUNT } from "./histogram/histogram.js";
export { AnalysisPanel } from "./ui/analysis-panel.js";
export { createFilterSlider } from "./ui/filter-slider.js";
export { ExposureFilter } from "./filters/exposure-filter.js";
export { createDefaultFilterRegistry } from "./filters/index.js";
