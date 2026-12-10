/**
 * Each strategy is one way of fetching results for the Search button.
 * The dispatcher in app.js validates filters and shows the results; a strategy
 * only decides when it applies and which request it sends.
 *
 * @typedef {Object} SearchInput
 * @property {string} query
 * @property {File | null} image
 * @property {Iterable<number>} seenRandomIds
 *
 * @typedef {Object} SearchStrategy
 * @property {string} name
 * @property {boolean} isRandom
 * @property {string} loadingKey      UI_TEXT key shown while fetching
 * @property {string} failedKey       UI_TEXT key shown when the request fails
 * @property {(input: SearchInput) => boolean} canHandle
 * @property {(params: URLSearchParams, input: SearchInput) => Promise<Response>} request
 */

/** @type {SearchStrategy} */
export const textSearchStrategy = {
  name: "text",
  isRandom: false,
  loadingKey: "searching",
  failedKey: "searchFailed",
  canHandle: (input) => Boolean(input.query),
  request(params, input) {
    params.set("q", input.query);
    return fetch(`/search?${params}`);
  },
};

/** @type {SearchStrategy} */
export const imageSearchStrategy = {
  name: "image",
  isRandom: false,
  loadingKey: "searchingByImage",
  failedKey: "imageSearchFailed",
  canHandle: (input) => Boolean(input.image),
  request(params, input) {
    const formData = new FormData();
    formData.append("file", input.image, input.image.name);
    return fetch(`/search/image?${params}`, { method: "POST", body: formData });
  },
};

/** @type {SearchStrategy} */
export const randomGalleryStrategy = {
  name: "random",
  isRandom: true,
  loadingKey: "loadingRandom",
  failedKey: "randomFailed",
  canHandle: () => true,
  request(params, input) {
    return fetch(`/gallery/random?${params}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ exclude_ids: [...input.seenRandomIds] }),
    });
  },
};

// Order is priority: the first strategy that can handle the input wins.
export const searchStrategies = [
  textSearchStrategy,
  imageSearchStrategy,
  randomGalleryStrategy,
];

export function chooseSearchStrategy(input, strategies = searchStrategies) {
  return strategies.find((strategy) => strategy.canHandle(input));
}
