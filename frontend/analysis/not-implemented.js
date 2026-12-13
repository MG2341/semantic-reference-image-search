/**
 * Shared error for framework methods that are still contracts, not code.
 * Thrown by the renderer, histogram, and panel stubs until they are built.
 */
export class NotImplementedError extends Error {
  constructor(what) {
    super(`${what} is not implemented yet`);
    this.name = "NotImplementedError";
  }
}
