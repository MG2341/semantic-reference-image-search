// Concrete image filters live in this folder, one module per filter, and are
// registered in createDefaultFilterRegistry() below.
//
// Registering a filter is enough: the pipeline orders it, the panel builds its
// slider from the base class metadata, and the renderer uploads the uniforms
// returned by `uniformValues`.

import { FilterRegistry } from "../pipeline/filter-registry.js";
import { ExposureFilter } from "./exposure-filter.js";

export function createDefaultFilterRegistry() {
  const registry = new FilterRegistry();
  registry.register(ExposureFilter);
  return registry;
}
