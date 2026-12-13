/**
 * Renders the proxied artwork with the current filter pipeline.
 *
 * The visible canvas is the interactive preview. A smaller offscreen render
 * target for histogram readback is planned but not implemented yet; until
 * then `readAnalysisPixels()` throws.
 *
 * The renderer is deliberately generic: it uploads every uniform returned by
 * each filter in the pipeline. A new pointwise filter therefore needs a shader
 * uniform and a filter class, not a change here.
 */

import { NotImplementedError } from "../not-implemented.js";

export const DEFAULT_ANALYSIS_SIZE = 512;
export const DEFAULT_MAX_DISPLAY_SIZE = 2560;

const VERTEX_SHADER = `#version 300 es
in vec2 aPosition;
out vec2 vTextureCoord;

void main() {
  vTextureCoord = aPosition * 0.5 + 0.5;
  gl_Position = vec4(aPosition, 0.0, 1.0);
}`;

// One fragment shader holds every pointwise filter. Each filter only supplies
// the uniform it owns; filters that are at their neutral value upload the
// neutral value, which leaves the pixel unchanged.
const FRAGMENT_SHADER = `#version 300 es
precision highp float;

in vec2 vTextureCoord;
out vec4 outColor;

uniform sampler2D uImage;
uniform float uExposure;

void main() {
  vec4 color = texture(uImage, vTextureCoord);
  color.rgb *= pow(2.0, uExposure);
  outColor = vec4(clamp(color.rgb, 0.0, 1.0), color.a);
}`;

// A single oversized triangle covers the clip-space square without needing an
// index buffer.
const VERTICES = new Float32Array([-1, -1, 3, -1, -1, 3]);

function compileShader(gl, type, source) {
  const shader = gl.createShader(type);
  gl.shaderSource(shader, source);
  gl.compileShader(shader);
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
    const log = gl.getShaderInfoLog(shader);
    gl.deleteShader(shader);
    throw new Error(`Shader compilation failed: ${log}`);
  }
  return shader;
}

function linkProgram(gl, vertexShader, fragmentShader) {
  const program = gl.createProgram();
  gl.attachShader(program, vertexShader);
  gl.attachShader(program, fragmentShader);
  gl.linkProgram(program);
  gl.deleteShader(vertexShader);
  gl.deleteShader(fragmentShader);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    const log = gl.getProgramInfoLog(program);
    gl.deleteProgram(program);
    throw new Error(`Shader linking failed: ${log}`);
  }
  return program;
}

export class ImageRenderer {
  #ready = false;

  /**
   * @param {object} options
   * @param {HTMLCanvasElement} options.displayCanvas Canvas visible in the viewer.
   * @param {number} [options.analysisSize] Longest side of the future analysis target.
   * @param {number} [options.maxDisplaySize] Longest side of the display render.
   */
  constructor({
    displayCanvas,
    analysisSize = DEFAULT_ANALYSIS_SIZE,
    maxDisplaySize = DEFAULT_MAX_DISPLAY_SIZE,
  }) {
    if (!displayCanvas || typeof displayCanvas.getContext !== "function") {
      throw new TypeError("displayCanvas must be a canvas element");
    }
    if (!Number.isInteger(analysisSize) || analysisSize < 16) {
      throw new RangeError("analysisSize must be an integer of at least 16");
    }
    if (!Number.isInteger(maxDisplaySize) || maxDisplaySize < 16) {
      throw new RangeError("maxDisplaySize must be an integer of at least 16");
    }
    this.displayCanvas = displayCanvas;
    this.analysisSize = analysisSize;
    this.maxDisplaySize = maxDisplaySize;
    this.gl = displayCanvas.getContext("webgl2", {
      alpha: true,
      antialias: false,
      premultipliedAlpha: false,
    });
    this.texture = null;
    this.uniformLocations = new Map();

    if (this.gl) {
      const gl = this.gl;
      this.program = linkProgram(
        gl,
        compileShader(gl, gl.VERTEX_SHADER, VERTEX_SHADER),
        compileShader(gl, gl.FRAGMENT_SHADER, FRAGMENT_SHADER)
      );
      this.vertexArray = gl.createVertexArray();
      this.vertexBuffer = gl.createBuffer();
      gl.bindVertexArray(this.vertexArray);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.vertexBuffer);
      gl.bufferData(gl.ARRAY_BUFFER, VERTICES, gl.STATIC_DRAW);
      const position = gl.getAttribLocation(this.program, "aPosition");
      gl.enableVertexAttribArray(position);
      gl.vertexAttribPointer(position, 2, gl.FLOAT, false, 0, 0);
      gl.bindVertexArray(null);

      displayCanvas.addEventListener("webglcontextlost", (event) => {
        event.preventDefault();
        this.#ready = false;
      });
    }
  }

  /** True when this browser can render filtered images. */
  get supported() {
    return this.gl !== null && this.gl !== undefined;
  }

  /** True once a source image has been loaded and the renderer can draw. */
  get ready() {
    return this.#ready;
  }

  /**
   * Decode a source image. The source must be same-origin (the image proxy
   * guarantees this) so the canvas is not tainted and pixels can be read.
   *
   * @param {HTMLImageElement|ImageBitmap|HTMLCanvasElement} source
   * @returns {Promise<void>}
   */
  async load(source) {
    if (!this.supported) {
      throw new Error("WebGL is not available in this browser");
    }
    if (!source) {
      throw new TypeError("ImageRenderer.load expects an image source");
    }
    if (typeof source.decode === "function" && !source.complete) {
      await source.decode();
    }
    const width = source.naturalWidth ?? source.width ?? 0;
    const height = source.naturalHeight ?? source.height ?? 0;
    if (!width || !height) {
      throw new Error("The image has no pixels to render");
    }

    const scale = Math.min(1, this.maxDisplaySize / Math.max(width, height));
    const drawWidth = Math.max(1, Math.round(width * scale));
    const drawHeight = Math.max(1, Math.round(height * scale));
    const upload = scale < 1
      ? this.#downscale(source, drawWidth, drawHeight)
      : source;
    const gl = this.gl;
    this.displayCanvas.width = drawWidth;
    this.displayCanvas.height = drawHeight;
    if (this.texture) gl.deleteTexture(this.texture);
    this.texture = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, this.texture);
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true);
    gl.texImage2D(
      gl.TEXTURE_2D,
      0,
      gl.RGBA,
      gl.RGBA,
      gl.UNSIGNED_BYTE,
      upload
    );
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.bindTexture(gl.TEXTURE_2D, null);
    this.#ready = true;
  }

  #downscale(source, width, height) {
    const canvas = typeof OffscreenCanvas === "function"
      ? new OffscreenCanvas(width, height)
      : globalThis.document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const context = canvas.getContext("2d");
    if (!context) {
      throw new Error("Could not create a canvas to resize the image");
    }
    context.drawImage(source, 0, 0, width, height);
    return canvas;
  }

  /**
   * Draw the display preview with every filter applied.
   *
   * @param {import("../pipeline/filter-pipeline.js").FilterPipeline} pipeline
   */
  render(pipeline) {
    if (!this.#ready || !this.texture) {
      throw new Error("ImageRenderer has no image loaded");
    }
    if (!pipeline || !Array.isArray(pipeline.filters)) {
      throw new TypeError("render() expects a FilterPipeline");
    }

    const gl = this.gl;
    const canvas = this.displayCanvas;
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.useProgram(this.program);
    gl.bindVertexArray(this.vertexArray);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, this.texture);
    const image = this.#uniformLocation("uImage");
    if (image) gl.uniform1i(image, 0);

    for (const filter of pipeline.filters) {
      for (const [name, value] of Object.entries(filter.uniformValues)) {
        const location = this.#uniformLocation(name);
        if (location) gl.uniform1f(location, value);
      }
    }

    gl.drawArrays(gl.TRIANGLES, 0, 3);
    gl.bindVertexArray(null);
  }

  #uniformLocation(name) {
    if (!this.uniformLocations.has(name)) {
      this.uniformLocations.set(
        name,
        this.gl.getUniformLocation(this.program, name)
      );
    }
    return this.uniformLocations.get(name);
  }

  /**
   * Render the analysis target with the same pipeline and return its pixels.
   * Not implemented yet; the histogram is the next step.
   *
   * @param {import("../pipeline/filter-pipeline.js").FilterPipeline} pipeline
   * @returns {Uint8ClampedArray}
   */
  readAnalysisPixels(pipeline) {
    void pipeline;
    throw new NotImplementedError("ImageRenderer.readAnalysisPixels");
  }

  /** Forget the current image, e.g. when the viewer closes. */
  dispose() {
    if (this.gl && this.texture) {
      this.gl.deleteTexture(this.texture);
    }
    this.texture = null;
    this.#ready = false;
    this.uniformLocations.clear();
  }
}
