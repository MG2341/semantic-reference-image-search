# Image analysis framework

Status: **display rendering, the adjustment panel, and the exposure filter are
implemented and wired into the artwork viewer.** Histogram analysis is still a
contract: the renderer can draw the filtered image, but it cannot yet return
analysis pixels for binning.

## Files

```text
frontend/analysis/
  index.js                        public surface (import from here)
  not-implemented.js              error thrown by the unfinished stubs
  pipeline/
    image-filter.js               abstract base class: value, slider, uniforms
    filter-stages.js              fixed pipeline order
    filter-registry.js            registered filter types
    filter-pipeline.js            live values for one artwork
  rendering/
    image-renderer.js             WebGL display renderer
  histogram/
    histogram.js                  binning contract (stub)
    histogram-worker.js           future off-main-thread binning
  ui/
    filter-slider.js              generic slider for any ImageFilter
    analysis-panel.js             adjustment panel (sliders + reset)
  filters/
    exposure-filter.js            exposure (first concrete filter)
    index.js                      wiring point for concrete filters
```

## Contracts

### Every filter is an `ImageFilter`

A filter *is* its slider. The base class owns the value, range, step, neutral
value, pipeline position, uniform name, and the description the UI renders.
Subclasses only supply metadata:

```js
import { ImageFilter } from "../pipeline/image-filter.js";
import { FILTER_STAGES } from "../pipeline/filter-stages.js";

export class GammaFilter extends ImageFilter {
  constructor() {
    super({
      id: "gamma",
      label: "Gamma",
      min: 0.2,
      max: 3,
      step: 0.01,
      defaultValue: 1,          // neutral value = image unchanged
      stage: FILTER_STAGES.gamma,
      uniform: "uGamma",        // GLSL uniform the renderer uploads
    });
  }
}
```

Then register it once in `filters/index.js`:

```js
registry.register(GammaFilter);
```

Everything else is generic: `FilterPipeline` sorts it, `createFilterSlider()`
renders its control, and the renderer uploads `uniformValues`.

Rules enforced by the base class:

- `id` is unique, lower-case kebab-case, and used as the saved-state key.
- `min < max`, `step > 0`, and `defaultValue` lies inside the range.
- `stage` is a position from `FILTER_STAGES`; the order is fixed and documented
  so presets stay predictable.
- Assigning a value outside the range clamps it.
- `isNeutral` / `reset()` are defined against `defaultValue`, so a filter is
  skipped when untouched and a global reset is trivial.

### Pipeline order

`exposure → levels → contrast → gamma → color → curves → spatial`

Filters at the same stage are ordered by id. New filters must pick a stage
rather than reorder existing ones.

### One render source for preview and histogram

The renderer draws the display preview at a capped size (default 2560 px). A
small analysis copy (default 512 px) is still to be added; the histogram will
read only that copy. This keeps binning cost constant regardless of artwork
resolution and guarantees the graph matches the adjusted image.

The image must stay same-origin, which `GET /api/image-proxy` already ensures;
otherwise the canvas is tainted and WebGL cannot upload the texture. When the
proxy fails and the viewer falls back to a museum URL, the adjustments panel is
disabled because that image cannot be filtered.

### Serialization

`FilterPipeline.toJSON()` writes only active filters as `{ id, value }` entries;
`applyJSON()` ignores unknown ids so state from older builds still loads.
Values are never stored in the database — future persistence belongs in
`localStorage` or the URL.

## Intentionally missing

- Additional filters (value, contrast, saturation, gamma, hue, ...).
- The analysis render target, histogram binning, normalization, and worker
  protocol.
- Histogram canvases, compare controls, and presets.
- FBO ping-pong for future spatial passes.

## How the viewer uses it

1. `index.html` contains the display canvas, the analysis panel mount, and the
   reset button inside the artwork dialog.
2. On open, `artwork-viewer.js` creates a `FilterPipeline` from the registry and
   an `AnalysisPanel`, and loads the proxied image into an `ImageRenderer`.
3. Slider edits and the reset button request one `requestAnimationFrame` render.
   The canvas is shown only while a filter changes the image; at neutral the
   original `<img>` remains visible, which keeps the fallback path intact.
4. Closing the dialog destroys the panel and disposes the renderer.

To add a filter, add its shader uniform to `ImageRenderer`'s fragment shader,
create the `ImageFilter` subclass, and register it in `filters/index.js`.

## Testing plan

- Unit: base-class validation, clamping, neutrality, pipeline ordering,
  serialization round-trip.
- Browser: the exposure slider changes the rendered brightness, reset restores
  neutral, and reopening an artwork starts clean (see
  `tests/test_viewer.py::test_exposure_slider_brightens_and_darkens_the_rendered_image`).
- Add histogram assertions when the analysis target exists.
- Pixel comparisons use a small tolerance, since GPU output can differ by one
  colour step.
