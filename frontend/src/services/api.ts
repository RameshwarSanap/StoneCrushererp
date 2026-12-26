/**
 * Same-origin API client using Django session cookies + CSRF header.
 * Security rule: NEVER store authentication tokens in localStorage/sessionStorage.
 */

export interface ApiErrorEnvelope {
  error: {
    code: string;
    message: string;
    details: Record<string, unknown> | unknown[];
    request_id: string | null;
  };
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string | null;
  readonly details: unknown;

  constructor(status: number, code: string, message: string, requestId: string | null, details?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.requestId = requestId;
    this.details = details;
  }
}

export function getCookie(name: string): string | null {
  if (typeof document === "undefined") {
    return null;
  }
  const encodedName = encodeURIComponent(name);
  const cookies = document.cookie ? document.cookie.split(";") : [];
  for (const raw of cookies) {
    const trimmed = raw.trim();
    if (trimmed.startsWith(`${encodedName}=`)) {
      return decodeURIComponent(trimmed.slice(encodedName.length + 1));
    }
  }
  return null;
}

export function generateIdempotencyKey(): string {
  return crypto.randomUUID();
}

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "/api/v1";

export interface RequestOptions extends Omit<RequestInit, "body"> {
  body?: unknown;
  idempotencyKey?: string;
  rawUrl?: boolean;
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { body, idempotencyKey, rawUrl = false, headers: customHeaders, method = "GET", ...rest } = options;
  const url = rawUrl ? path : `${API_BASE}${path.startsWith("/") ? path : `/${path}`}`;

  const headers = new Headers(customHeaders);
  headers.set("Accept", "application/json");

  const isUnsafe = !["GET", "HEAD", "OPTIONS", "TRACE"].includes(method.toUpperCase());
  if (isUnsafe) {
    const csrf = getCookie("csrftoken");
    if (csrf) {
      headers.set("X-CSRFToken", csrf);
    }
  }
  if (idempotencyKey) {
    headers.set("Idempotency-Key", idempotencyKey);
  }

  let serializedBody: BodyInit | undefined;
  if (body !== undefined) {
    if (body instanceof FormData) {
      serializedBody = body;
    } else {
      headers.set("Content-Type", "application/json");
      serializedBody = JSON.stringify(body);
    }
  }

  const response = await fetch(url, {
    ...rest,
    method,
    headers,
    body: serializedBody,
    credentials: "include",
  });

  if (response.status === 204) {
    return undefined as T;
  }

  const contentType = response.headers.get("content-type") ?? "";
  const isJson = contentType.includes("application/json");
  const payload: unknown = isJson ? await response.json() : await response.text();

  if (!response.ok) {
    if (isJson && payload && typeof payload === "object" && "error" in payload) {
      const env = (payload as ApiErrorEnvelope).error;
      throw new ApiError(
        response.status,
        env.code || "request_failed",
        env.message || "Request failed.",
        env.request_id ?? response.headers.get("X-Request-ID"),
        env.details,
      );
    }
    throw new ApiError(
      response.status,
      "http_error",
      `Request failed with status ${response.status}.`,
      response.headers.get("X-Request-ID"),
    );
  }

  return payload as T;
}

export interface LivenessResponse {
  status: string;
  service: string;
}

export interface ReadinessResponse {
  status: string;
  checks: Record<string, string>;
}

export function fetchLiveness(): Promise<LivenessResponse> {
  return apiRequest<LivenessResponse>("/health/live", { rawUrl: true });
}

export function fetchReadiness(): Promise<ReadinessResponse> {
  return apiRequest<ReadinessResponse>("/health/ready", { rawUrl: true });
}
