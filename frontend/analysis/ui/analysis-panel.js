import { FilterPipeline } from "../pipeline/filter-pipeline.js";
import { createFilterSlider } from "./filter-slider.js";

/**
 * The artwork adjustment panel: one slider per pipeline filter plus reset.
 *
 * The panel does not know which filters exist. It reads them from the
 * FilterPipeline, builds every control with `createFilterSlider()`, and calls
 * `onChange` after each edit so the viewer can request a render.
 *
 * Histogram canvases are not part of this step; they will be added beside the
 * controls when the histogram is implemented.
 */
export class AnalysisPanel {
  #sliders = [];
  #resetButton = null;
  #status = null;
  #opened = false;
  #enabled = true;

  /**
   * @param {object} options
   * @param {HTMLElement} options.mount Element that receives the controls.
   * @param {FilterPipeline} options.pipeline Pipeline for the open artwork.
   * @param {object} [options.text] UI strings, injected like other components.
   * @param {Document} [options.document]
   * @param {(filter: import("../pipeline/image-filter.js").ImageFilter|null) => void}
   *   [options.onChange] Called after a slider edit (with the filter) or a
   *   reset (with null).
   */
  constructor({
    mount,
    pipeline,
    text = {},
    document: doc = globalThis.document,
    onChange = () => {},
  }) {
    if (!mount || typeof mount.append !== "function") {
      throw new TypeError("mount must be an element");
    }
    if (!(pipeline instanceof FilterPipeline)) {
      throw new TypeError("pipeline must be a FilterPipeline");
    }
    if (!doc || typeof doc.createElement !== "function") {
      throw new TypeError("document must provide createElement()");
    }
    if (typeof onChange !== "function") {
      throw new TypeError("onChange must be a function");
    }
    this.mount = mount;
    this.pipeline = pipeline;
    this.text = text;
    this.document = doc;
    this.onChange = onChange;
  }

  /** True once controls are mounted. */
  get ready() {
    return this.#opened;
  }

  /** Build the controls and mount them. */
  open() {
    if (this.#opened) return;
    const doc = this.document;
    this.mount.replaceChildren();

    const header = doc.createElement("div");
    header.className = "analysis-header";
    const heading = doc.createElement("h3");
    heading.textContent = this.text.adjustmentsLabel ?? "Adjustments";
    this.#resetButton = doc.createElement("button");
    this.#resetButton.type = "button";
    this.#resetButton.className = "analysis-reset";
    this.#resetButton.textContent = this.text.resetAdjustments ?? "Reset";
    this.#resetButton.addEventListener("click", () => {
      this.pipeline.resetAll();
      this.refresh();
      this.onChange(null);
    });
    header.append(heading, this.#resetButton);

    const controls = doc.createElement("div");
    controls.className = "analysis-controls";
    this.#sliders = this.pipeline.filters.map((filter) =>
      createFilterSlider({
        filter,
        document: doc,
        onChange: () => {
          this.refresh();
          this.onChange(filter);
        },
      })
    );
    for (const slider of this.#sliders) controls.append(slider.element);

    this.#status = doc.createElement("p");
    this.#status.className = "analysis-status";
    this.#status.setAttribute("role", "status");
    this.#status.setAttribute("aria-live", "polite");
    this.#status.hidden = true;

    this.mount.append(header, controls, this.#status);
    this.#opened = true;
    this.setEnabled(this.#enabled);
  }

  /**
   * Enable or disable every control, optionally explaining why.
   *
   * @param {boolean} enabled
   * @param {string} [message] Shown while disabled.
   */
  setEnabled(enabled, message = "") {
    this.#enabled = Boolean(enabled);
    if (!this.#opened) return;
    for (const slider of this.#sliders) slider.setDisabled(!this.#enabled);
    this.#resetButton.disabled = !this.#enabled || this.pipeline.isNeutral;
    this.#status.textContent = this.#enabled ? "" : message;
    this.#status.hidden = this.#enabled || !message;
  }

  /** Refresh slider positions and the reset button from current values. */
  sync() {
    this.refresh();
  }

  /** Mirror pipeline values into the controls. */
  refresh() {
    if (!this.#opened) return;
    for (const slider of this.#sliders) slider.sync();
    this.#resetButton.disabled = !this.#enabled || this.pipeline.isNeutral;
  }

  /** Remove the controls and their listeners. */
  close() {
    if (!this.#opened) return;
    this.mount.replaceChildren();
    this.#sliders = [];
    this.#resetButton = null;
    this.#status = null;
    this.#opened = false;
  }

  /** Release DOM and listeners. */
  destroy() {
    this.close();
  }
}
