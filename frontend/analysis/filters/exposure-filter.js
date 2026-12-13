import { ImageFilter } from "../pipeline/image-filter.js";
import { FILTER_STAGES } from "../pipeline/filter-stages.js";

/**
 * Exposure in photographic stops: +1 doubles the light, -1 halves it.
 *
 * The value is uploaded to the renderer as `uExposure`, which multiplies each
 * colour channel by `2^value`. The neutral value is 0 (no change), and the
 * slider range keeps the effect useful without immediately clipping every
 * highlight.
 */
export class ExposureFilter extends ImageFilter {
  constructor() {
    super({
      id: "exposure",
      label: "Exposure",
      min: -2,
      max: 2,
      step: 0.05,
      defaultValue: 0,
      stage: FILTER_STAGES.exposure,
      uniform: "uExposure",
      unit: " EV",
    });
  }
}
