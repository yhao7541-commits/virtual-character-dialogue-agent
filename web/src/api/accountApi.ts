import { apiRequest } from "./client";

export function changePassword(
  currentPassword: string,
  newPassword: string,
): Promise<void> {
  return apiRequest<void>("/api/v1/account/password", {
    method: "POST",
    body: JSON.stringify({
      current_password: currentPassword,
      new_password: newPassword,
    }),
  });
}

export async function downloadAccountExport(): Promise<void> {
  const response = await fetch("/api/v1/account/export", {
    credentials: "include",
  });
  if (!response.ok) {
    throw new Error("数据导出失败，请稍后重试");
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = "character-echo-data.json";
  anchor.click();
  URL.revokeObjectURL(url);
}

export function deleteAccount(password: string): Promise<void> {
  return apiRequest<void>("/api/v1/account", {
    method: "DELETE",
    body: JSON.stringify({ password }),
  });
}
