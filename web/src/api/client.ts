import { clearAuth, getAccessToken } from "../stores/authStore";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL?.replace(/\/$/, "") ?? "";
const NETWORK_ERROR_MESSAGE = "网络连接失败，请检查网络后重试。";

const ERROR_MESSAGES: Record<number, string> = {
  400: "请求信息有误，请检查后重试。",
  401: "登录状态已失效，请重新登录。",
  403: "当前账户无权执行此操作。",
  404: "请求的内容不存在。",
  409: "请求发生冲突，请刷新后重试。",
  429: "操作过于频繁，请稍后重试。"
};

const DETAIL_MESSAGES: Record<string, string> = {
  "Invalid email or password.": "邮箱或密码错误，请重试。",
  "Registration could not be completed.": "注册未完成，请检查填写信息。",
  "Onboarding could not be completed.": "请确认 AI 身份并选择陪伴偏好。",
  "Authentication required.": "登录状态已失效，请重新登录。",
  "Account deletion could not be completed.": "账户操作未完成，请检查后重试。"
};

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly detail: string | null = null,
    readonly response: ApiErrorResponseMetadata = {
      trustedJson: false,
      detailKind: "invalid"
    }
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export type ApiErrorResponseMetadata = {
  trustedJson: boolean;
  detailKind: "string" | "validation" | "invalid";
};

export async function apiRequest<T>(
  path: string,
  init: RequestInit = {}
): Promise<T> {
  const requestUrl = new URL(
    `${API_BASE_URL}${path}`,
    window.location.origin
  );
  const headers = new Headers(init.headers);
  const token = getAccessToken();

  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers
    });
  } catch {
    throw new ApiError(NETWORK_ERROR_MESSAGE, 0);
  }

  if (
    response.status === 401 &&
    token !== null &&
    getAccessToken() === token
  ) {
    clearAuth();
  }
  if (!response.ok) {
    const error = await readError(
      response,
      isExpectedResponseTarget(requestUrl, response.url)
    );
    throw new ApiError(
      error.message,
      response.status,
      error.detail,
      error.response
    );
  }
  if (response.status === 204) {
    return undefined as T;
  }
  if (
    !isExpectedResponseTarget(requestUrl, response.url, false) ||
    !isJsonContentType(response.headers.get("Content-Type"))
  ) {
    throw invalidSuccessResponse(response.status);
  }
  try {
    return (await response.json()) as T;
  } catch {
    throw invalidSuccessResponse(response.status);
  }
}

function invalidSuccessResponse(status: number): ApiError {
  return new ApiError(
    "The server returned an invalid response.",
    status,
    null,
    { trustedJson: false, detailKind: "invalid" }
  );
}

async function readError(
  response: Response,
  expectedTarget: boolean
): Promise<{
  message: string;
  detail: string | null;
  response: ApiErrorResponseMetadata;
}> {
  if (!isJsonContentType(response.headers.get("Content-Type"))) {
    return invalidError(response.status);
  }
  try {
    const data = (await response.json()) as unknown;
    if (!hasOnlyDetail(data)) return invalidError(response.status);
    if (typeof data.detail === "string" && data.detail.trim()) {
      const detail = data.detail.trim();
      return {
        message:
          DETAIL_MESSAGES[detail] ??
          (containsChinese(detail) ? detail : fallbackMessage(response.status)),
        detail,
        response: { trustedJson: expectedTarget, detailKind: "string" }
      };
    }
    if (
      response.status === 422 &&
      isFastApiValidationDetail(data.detail)
    ) {
      return {
        message: fallbackMessage(response.status),
        detail: null,
        response: { trustedJson: expectedTarget, detailKind: "validation" }
      };
    }
    return invalidError(response.status);
  } catch {
    return invalidError(response.status);
  }
}

function invalidError(status: number) {
  return {
    message: fallbackMessage(status),
    detail: null,
    response: {
      trustedJson: false,
      detailKind: "invalid" as const
    }
  };
}

function isFastApiValidationDetail(value: unknown): boolean {
  return (
    Array.isArray(value) &&
    value.length > 0 &&
    value.every((item) => {
      if (!item || typeof item !== "object") return false;
      const issue = item as Record<string, unknown>;
      const allowedKeys = new Set(["type", "loc", "msg", "input", "ctx", "url"]);
      return (
        Object.keys(issue).every((key) => allowedKeys.has(key)) &&
        typeof issue.type === "string" &&
        Array.isArray(issue.loc) &&
        issue.loc.every(
          (part) => typeof part === "string" || typeof part === "number"
        ) &&
        typeof issue.msg === "string" &&
        (issue.ctx === undefined ||
          (typeof issue.ctx === "object" &&
            issue.ctx !== null &&
            !Array.isArray(issue.ctx))) &&
        (issue.url === undefined || typeof issue.url === "string")
      );
    })
  );
}

function hasOnlyDetail(value: unknown): value is { detail: unknown } {
  return (
    !!value &&
    typeof value === "object" &&
    !Array.isArray(value) &&
    Object.keys(value).length === 1 &&
    Object.hasOwn(value, "detail")
  );
}

function isJsonContentType(value: string | null): boolean {
  return value?.split(";", 1)[0].trim().toLowerCase() === "application/json";
}

function isExpectedResponseTarget(
  requestUrl: URL,
  responseUrl: string,
  allowMissing = true
): boolean {
  try {
    if (!responseUrl) return allowMissing;
    const finalUrl = new URL(responseUrl, window.location.origin);
    return (
      finalUrl.origin === requestUrl.origin &&
      finalUrl.pathname === requestUrl.pathname &&
      finalUrl.search === requestUrl.search
    );
  } catch {
    return false;
  }
}

function fallbackMessage(status: number): string {
  return ERROR_MESSAGES[status] ?? "服务暂时不可用，请稍后重试。";
}

function containsChinese(value: string): boolean {
  return /[\u3400-\u9fff]/u.test(value);
}
