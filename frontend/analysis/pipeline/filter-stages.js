/**
 * Pipeline positions for filters.
 *
 * Filters run from the lowest stage to the highest, and filters that share a
 * stage are ordered by id. The order is fixed on purpose: it keeps presets,
 * saved state, and the shader maths predictable as filters are added.
 *
 * Exposure is implemented today; the other positions are reserved for the
 * filters planned next.
 */
export const FILTER_STAGES = Object.freeze({
  exposure: 10,
  levels: 20,
  contrast: 30,
  gamma: 40,
  color: 50,
  curves: 60,
  spatial: 70,
});
