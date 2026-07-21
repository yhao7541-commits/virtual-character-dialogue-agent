import { useEffect, useSyncExternalStore } from "react";

import {
  getCompanionOutboxController,
  type CompanionOutboxCallbacks,
  type CompanionOutboxRuntime
} from "./companionOutboxScheduler";

export {
  disposeAllCompanionOutboxes,
  disposeCompanionOutboxScope
} from "./companionOutboxScheduler";

export type UseCompanionOutboxOptions = CompanionOutboxRuntime &
  CompanionOutboxCallbacks & {
    accountId: string;
    conversationId: string;
  };

export function useCompanionOutbox(options: UseCompanionOutboxOptions) {
  const controller = getCompanionOutboxController(
    options.accountId,
    options.conversationId
  );
  controller.configure(options);

  const snapshot = useSyncExternalStore(
    controller.subscribe,
    controller.getSnapshot,
    controller.getSnapshot
  );

  useEffect(
    () =>
      controller.attach({
        onResult: options.onResult,
        onRebuildConversation: options.onRebuildConversation,
        onScopeMigrated: options.onScopeMigrated,
        onUnauthorized: options.onUnauthorized,
        onError: options.onError
      }),
    [
      controller,
      options.onError,
      options.onRebuildConversation,
      options.onResult,
      options.onScopeMigrated,
      options.onUnauthorized
    ]
  );

  return {
    ...snapshot,
    enqueue: controller.enqueue.bind(controller),
    retryFailed: controller.retryFailed.bind(controller),
    abandon: controller.abandon.bind(controller),
    acknowledgeRecovery: controller.acknowledgeRecovery.bind(controller),
    recoverDrafts: controller.recoverDrafts.bind(controller),
    reconcileNow: controller.reconcileNow.bind(controller)
  };
}
