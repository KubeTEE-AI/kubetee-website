/** An error whose text is written for the visitor. */
export class PageError extends Error {}

/** What to show for an error. A library's own text is of no use to a visitor, so it is not shown. */
export const told = (error: unknown): string =>
  error instanceof PageError ? error.message : 'The network gave no answer. Check your connection and try again.';
