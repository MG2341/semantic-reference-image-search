/**
 * @template T
 * @typedef {object} FilterField
 * @property {string} name
 * @property {T} value
 * @property {(value: T) => void} setValue
 * @property {(params: URLSearchParams) => void} appendTo
 */

/**
 * @typedef {FilterField<string[]> & {
 *   setOptions: (options: string[]) => void,
 *   matchesNothing: boolean
 * }} MultiChoiceFilterField
 * @typedef {{from: number | null, to: number | null}} YearRange
 * @typedef {FilterField<YearRange>} YearRangeFilterField
 */

/** @param {string} name */
function requireName(name) {
  if (typeof name !== "string" || !name.trim()) {
    throw new TypeError("Filter parameter name must not be empty");
  }
}

/**
 * @param {string} name
 * @returns {MultiChoiceFilterField}
 */
export function createMultiChoiceFilter(name) {
  requireName(name);
  /** @type {string[]} */
  let selected = [];
  /** @type {Set<string> | null} */
  let options = null;
  return {
    name,
    get value() {
      return [...selected];
    },
    get matchesNothing() {
      return options !== null && options.size > 0 && selected.length === 0;
    },
    setOptions(values) {
      if (!Array.isArray(values) ||
          values.some((value) => typeof value !== "string" || !value.trim())) {
        throw new TypeError("Filter options must be non-empty strings");
      }
      options = new Set(values);
      selected = [...options];
    },
    setValue(values) {
      if (!Array.isArray(values) ||
          values.some((value) => typeof value !== "string" || !value.trim())) {
        throw new TypeError("Filter choices must be non-empty strings");
      }
      const available = options;
      if (available !== null && values.some((value) => !available.has(value))) {
        throw new RangeError("Filter choices must be available options");
      }
      selected = [...new Set(values)];
    },
    appendTo(params) {
      if (this.matchesNothing) {
        throw new Error("Cannot serialize a filter with no selected options");
      }
      if (options !== null && selected.length === options.size) return;
      for (const value of selected) params.append(name, value);
    },
  };
}

/**
 * @param {string} name
 * @param {string} fromParameter
 * @param {string} toParameter
 * @returns {YearRangeFilterField}
 */
export function createYearRangeFilter(name, fromParameter, toParameter) {
  requireName(name);
  requireName(fromParameter);
  requireName(toParameter);
  /** @type {YearRange} */
  let range = { from: null, to: null };
  return {
    name,
    get value() {
      return { ...range };
    },
    setValue(value) {
      if (!value || [value.from, value.to].some((year) =>
        year !== null && (!Number.isInteger(year) || year < 1 || year > 9999)
      )) {
        throw new RangeError("Years must be integers from 1 to 9999");
      }
      if (value.from !== null && value.to !== null && value.from > value.to) {
        throw new RangeError("From year must not be later than to year");
      }
      range = { from: value.from, to: value.to };
    },
    appendTo(params) {
      if (range.from !== null) params.append(fromParameter, String(range.from));
      if (range.to !== null) params.append(toParameter, String(range.to));
    },
  };
}
