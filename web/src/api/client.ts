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
    readonly detail: string | null = null
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export async function apiRequest<T>(
  path: string,
  init: RequestInit = {}
): Promise<T> {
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

  if (response.status === 401) {
    clearAuth();
  }
  if (!response.ok) {
    const error = await readError(response);
    throw new ApiError(error.message, response.status, error.detail);
  }
  if (response.status === 204) {
    return undefined as T;
  }

  return response.json() as Promise<T>;
}

async function readError(
  response: Response
): Promise<{ message: string; detail: string | null }> {
  try {
    const data = (await response.json()) as { detail?: unknown };
    if (typeof data.detail === "string" && data.detail.trim()) {
      const detail = data.detail.trim();
      return {
        message:
          DETAIL_MESSAGES[detail] ??
          (containsChinese(detail) ? detail : fallbackMessage(response.status)),
        detail
      };
    }
  } catch {
    // Use the stable, user-facing fallback below.
  }

  return { message: fallbackMessage(response.status), detail: null };
}

function fallbackMessage(status: number): string {
  return ERROR_MESSAGES[status] ?? "服务暂时不可用，请稍后重试。";
}

function containsChinese(value: string): boolean {
  return /[\u3400-\u9fff]/u.test(value);
}
