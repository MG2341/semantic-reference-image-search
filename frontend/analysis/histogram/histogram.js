/**
 * Accumulates per-channel histograms from analysis pixels.
 *
 * The renderer produces downscaled RGBA pixels after all filters, so the
 * histogram always follows the current image. Binning is kept separate from
 * rendering so it can move to the worker without changing its callers.
 *
 * This class is intentionally unimplemented; the contract is fixed here so the
 * renderer and panel can be written against it.
 */

import { NotImplementedError } from "../not-implemented.js";

export const DEFAULT_BIN_COUNT = 256;

export class Histogram {
  /**
   * @param {object} [options]
   * @param {number} [options.bins] Number of bins per channel.
   */
  constructor({ bins = DEFAULT_BIN_COUNT } = {}) {
    if (!Number.isInteger(bins) || bins < 2) {
      throw new RangeError("bins must be an integer of at least 2");
    }
    this.bins = bins;
  }

  /** Last computed result, or null before the first computation. */
  get result() {
    return null;
  }

  reset() {
    throw new NotImplementedError("Histogram.reset");
  }

  /**
   * Add RGBA pixels to the running totals.
   *
   * @param {Uint8ClampedArray|Uint8Array} rgba
   */
  addPixels(rgba) {
    throw new NotImplementedError("Histogram.addPixels");
  }

  /**
   * Finalize and return one normalized count array per channel plus
   * luminance, each `bins` entries long.
   *
   * @returns {{red: Float32Array, green: Float32Array, blue: Float32Array, luminance: Float32Array, pixels: number}}
   */
  compute() {
    throw new NotImplementedError("Histogram.compute");
  }
}
