import { ImageFilter } from "../pipeline/image-filter.js";

/**
 * Build one labelled range slider for an ImageFilter.
 *
 * Every filter gets an identical control; the panel never contains
 * filter-specific UI code. Filters that need a different widget later can
 * extend ImageFilter and provide their own control, but the default is this
 * slider.
 *
 * @param {object} options
 * @param {ImageFilter} options.filter Filter instance bound to the slider.
 * @param {Document} [options.document] Document used to create elements.
 * @param {(filter: ImageFilter) => void} [options.onChange] Called after each edit.
 * @returns {{element: HTMLElement, sync: () => void, destroy: () => void}}
 */
export function createFilterSlider({
  filter,
  document: doc = globalThis.document,
  onChange = () => {},
}) {
  if (!(filter instanceof ImageFilter)) {
    throw new TypeError("createFilterSlider expects an ImageFilter instance");
  }
  if (!doc || typeof doc.createElement !== "function") {
    throw new TypeError("document must provide createElement()");
  }

  const wrapper = doc.createElement("div");
  wrapper.className = "filter-control";
  wrapper.dataset.filterId = filter.id;

  const label = doc.createElement("label");
  label.htmlFor = `filter-${filter.id}`;

  const name = doc.createElement("span");
  name.className = "filter-control-name";
  name.textContent = filter.label;

  const value = doc.createElement("output");
  value.className = "filter-control-value";
  value.htmlFor = label.htmlFor;

  const input = doc.createElement("input");
  input.type = "range";
  input.id = label.htmlFor;
  input.className = "filter-control-slider";
  input.min = String(filter.min);
  input.max = String(filter.max);
  input.step = String(filter.step);
  input.value = String(filter.value);
  input.setAttribute("aria-label", `${filter.label} amount`);
  input.setAttribute("aria-valuetext", filter.formatValue(filter.value));

  label.append(name, value);

  function updateValue() {
    value.textContent = filter.formatValue(filter.value);
    input.setAttribute("aria-valuetext", filter.formatValue(filter.value));
  }

  input.addEventListener("input", () => {
    filter.value = Number(input.value);
    updateValue();
    onChange(filter);
  });

  wrapper.append(label, input);
  updateValue();

  return {
    element: wrapper,
    sync() {
      input.value = String(filter.value);
      updateValue();
    },
    /** Disable the control until an image can be rendered. */
    setDisabled(disabled) {
      input.disabled = disabled;
    },
    destroy() {
      wrapper.remove();
    },
  };
}
