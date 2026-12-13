/**
 * Placeholder for the histogram worker.
 *
 * The analysis pixels will be posted here so binning never blocks slider
 * dragging. The worker protocol is not defined yet; wire it together with the
 * histogram implementation.
 */

self.addEventListener("message", () => {
  // TODO: accumulate bins from the posted analysis pixels and post back the
  // per-channel results. Kept inert until the histogram is implemented.
});
