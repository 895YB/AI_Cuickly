import { ApiError } from "./api.ts";

/** A plain-language message for any error. */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  // fetch() rejects with TypeError when the network fails.
  if (error instanceof TypeError)
    return "Could not reach the server. Check your connection and try again.";
  if (error instanceof Error) return error.message;
  return "Something went wrong.";
}
