import { ImageFilter } from "./image-filter.js";

/**
 * One live instance of every filter of a single artwork's analysis panel.
 *
 * The pipeline owns the values; the renderer reads them, the panel edits them,
 * and `toJSON()` / `applyJSON()` move them in and out of storage. Ordering is
 * by `stage` and then by id.
 */
export class FilterPipeline {
  #filters;

  /**
   * @param {Array<typeof ImageFilter>} filterClasses Concrete filter classes.
   */
  constructor(filterClasses = []) {
    const filters = [];
    const seen = new Set();
    for (const FilterClass of filterClasses) {
      if (
        typeof FilterClass !== "function" ||
        !(FilterClass.prototype instanceof ImageFilter)
      ) {
        throw new TypeError("FilterPipeline expects ImageFilter subclasses");
      }
      const filter = new FilterClass();
      if (seen.has(filter.id)) {
        throw new Error(`Duplicate filter id: ${filter.id}`);
      }
      seen.add(filter.id);
      filters.push(filter);
    }
    filters.sort((a, b) => a.stage - b.stage || a.id.localeCompare(b.id));
    this.#filters = Object.freeze(filters);
  }

  /** Filters in execution order. */
  get filters() {
    return this.#filters;
  }

  /** True when every filter is at its neutral value. */
  get isNeutral() {
    return this.#filters.every((filter) => filter.isNeutral);
  }

  /** Filters that currently change the image. */
  get active() {
    return this.#filters.filter((filter) => !filter.isNeutral);
  }

  get(id) {
    return this.#filters.find((filter) => filter.id === id) ?? null;
  }

  /** Restore every filter to its neutral value. */
  resetAll() {
    for (const filter of this.#filters) filter.reset();
  }

  /** Slider descriptors for the panel, in execution order. */
  controls() {
    return this.#filters.map((filter) => filter.control);
  }

  /** Serialize only the active filters, so neutral state stays compact. */
  toJSON() {
    return this.active.map((filter) => filter.toJSON());
  }

  /**
   * Restore filters from saved state. Unknown ids are ignored so state saved
   * by an older build still loads.
   */
  applyJSON(saved) {
    if (!Array.isArray(saved)) {
      throw new TypeError("saved filter state must be an array");
    }
    const byId = new Map(this.#filters.map((filter) => [filter.id, filter]));
    for (const entry of saved) {
      const filter = byId.get(entry?.id);
      if (filter) filter.value = entry.value;
    }
  }
}
