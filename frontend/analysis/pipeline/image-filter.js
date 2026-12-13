/**
 * Base class for every image filter.
 *
 * A filter is a single adjustable value in the render pipeline. It owns the
 * value, the slider metadata the UI needs, and the uniforms the renderer
 * uploads. Concrete filters only declare their metadata in `super(...)` and,
 * when the default is not enough, override `uniformValues()`.
 *
 * Adding a filter later:
 *
 *   import { ImageFilter } from "../pipeline/image-filter.js";
 *   import { FILTER_STAGES } from "../pipeline/filter-stages.js";
 *
 *   export class GammaFilter extends ImageFilter {
 *     constructor() {
 *       super({
 *         id: "gamma",
 *         label: "Gamma",
 *         min: 0.2,
 *         max: 3,
 *         step: 0.01,
 *         defaultValue: 1,
 *         stage: FILTER_STAGES.gamma,
 *         uniform: "uGamma",
 *       });
 *     }
 *   }
 *
 * That is the whole filter: the pipeline orders it, the panel renders its
 * slider, and the renderer uploads `{ uGamma: value }`.
 */

function assertNonEmptyString(value, name) {
  if (typeof value !== "string" || !value.trim()) {
    throw new TypeError(`${name} must be a non-empty string`);
  }
}

function assertFiniteNumber(value, name) {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    throw new TypeError(`${name} must be a finite number`);
  }
}

const ID_PATTERN = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
const UNIFORM_PATTERN = /^[A-Za-z_][A-Za-z0-9_]*$/;

export class ImageFilter {
  #value;

  /**
   * @param {object} options
   * @param {string} options.id Unique kebab-case id, also used in saved state.
   * @param {string} options.label Human-readable name for the slider.
   * @param {number} options.min Lowest value the slider can produce.
   * @param {number} options.max Highest value the slider can produce.
   * @param {number} options.step Slider increment and display precision.
   * @param {number} options.defaultValue Value that leaves the image unchanged.
   * @param {number} options.stage Position in the pipeline; see FILTER_STAGES.
   * @param {string} options.uniform GLSL uniform name the value is uploaded to.
   * @param {string} [options.unit] Suffix shown after the value, e.g. "%".
   */
  constructor({
    id,
    label,
    min,
    max,
    step,
    defaultValue,
    stage,
    uniform,
    unit = "",
  }) {
    if (new.target === ImageFilter) {
      throw new TypeError(
        "ImageFilter is abstract; extend it and register the subclass instead"
      );
    }
    assertNonEmptyString(id, "id");
    if (!ID_PATTERN.test(id)) {
      throw new TypeError("id must be lower-case kebab-case, e.g. 'white-point'");
    }
    assertNonEmptyString(label, "label");
    assertFiniteNumber(min, "min");
    assertFiniteNumber(max, "max");
    assertFiniteNumber(step, "step");
    assertFiniteNumber(defaultValue, "defaultValue");
    assertFiniteNumber(stage, "stage");
    assertNonEmptyString(uniform, "uniform");
    if (!UNIFORM_PATTERN.test(uniform)) {
      throw new TypeError("uniform must be a valid GLSL identifier");
    }
    if (!Number.isInteger(stage) || stage < 0) {
      throw new RangeError("stage must be a non-negative integer");
    }
    if (min >= max) {
      throw new RangeError("min must be lower than max");
    }
    if (step <= 0) {
      throw new RangeError("step must be greater than zero");
    }
    if (defaultValue < min || defaultValue > max) {
      throw new RangeError("defaultValue must be within min and max");
    }
    if (typeof unit !== "string") {
      throw new TypeError("unit must be a string");
    }

    this.id = id;
    this.label = label;
    this.min = min;
    this.max = max;
    this.step = step;
    this.defaultValue = defaultValue;
    this.stage = stage;
    this.uniform = uniform;
    this.unit = unit;
    this.#value = defaultValue;
  }

  get value() {
    return this.#value;
  }

  /** Values outside the slider range are clamped, never stored. */
  set value(next) {
    assertFiniteNumber(next, "value");
    this.#value = Math.min(this.max, Math.max(this.min, next));
  }

  /** True when the filter currently leaves the image unchanged. */
  get isNeutral() {
    return this.#value === this.defaultValue;
  }

  /** Restore the neutral value. */
  reset() {
    this.#value = this.defaultValue;
  }

  /**
   * Everything the UI needs to build this filter's slider. The panel reads
   * this descriptor and does not know about individual filters.
   */
  get control() {
    return {
      kind: "slider",
      filterId: this.id,
      label: this.label,
      min: this.min,
      max: this.max,
      step: this.step,
      value: this.#value,
      defaultValue: this.defaultValue,
      unit: this.unit,
    };
  }

  /** Text shown next to the slider, e.g. "1.00". Override for custom units. */
  formatValue(value = this.#value) {
    const decimals = Number.isInteger(this.step)
      ? 0
      : String(this.step).split(".")[1]?.length ?? 2;
    return `${value.toFixed(decimals)}${this.unit}`;
  }

  /**
   * Uniforms uploaded for this filter. The default works for every filter
   * that only needs its single value; override it when a filter needs more.
   */
  get uniformValues() {
    return { [this.uniform]: this.#value };
  }

  /** Saved-state entry; only non-neutral filters are written by the pipeline. */
  toJSON() {
    return { id: this.id, value: this.#value };
  }

  /** Restore from a saved-state entry produced by toJSON(). */
  fromJSON(state) {
    if (state == null || state.id !== this.id) {
      throw new TypeError(`state does not belong to filter '${this.id}'`);
    }
    this.value = state.value;
  }
}
