import { FilterPipeline } from "./filter-pipeline.js";
import { ImageFilter } from "./image-filter.js";

/**
 * The set of filter types the application knows about.
 *
 * Concrete filters are registered once at startup; each artwork gets a fresh
 * FilterPipeline from `createPipeline()`, so panels for different artworks
 * never share values.
 */
export class FilterRegistry {
  #classes = new Map();

  /**
   * @param {typeof ImageFilter} FilterClass Concrete filter class with a
   *   no-argument constructor.
   */
  register(FilterClass) {
    if (
      typeof FilterClass !== "function" ||
      !(FilterClass.prototype instanceof ImageFilter)
    ) {
      throw new TypeError("register() expects an ImageFilter subclass");
    }
    const probe = new FilterClass();
    if (this.#classes.has(probe.id)) {
      throw new Error(`Filter '${probe.id}' is already registered`);
    }
    this.#classes.set(probe.id, FilterClass);
    return FilterClass;
  }

  unregister(id) {
    return this.#classes.delete(id);
  }

  has(id) {
    return this.#classes.has(id);
  }

  get(id) {
    return this.#classes.get(id) ?? null;
  }

  get size() {
    return this.#classes.size;
  }

  /** Registered classes in registration order (the pipeline sorts them). */
  classes() {
    return [...this.#classes.values()];
  }

  createPipeline() {
    return new FilterPipeline(this.classes());
  }
}
