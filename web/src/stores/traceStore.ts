import { useSyncExternalStore } from "react";

import type { SkillTraceItem } from "../types";

type TraceListener = () => void;

const EMPTY_TRACE: SkillTraceItem[] = [];

let activeCharacterId = "character_001";
let traceByCharacter: Record<string, SkillTraceItem[]> = {};
const listeners = new Set<TraceListener>();

export function setActiveTraceCharacter(characterId: string) {
  activeCharacterId = safeCharacterId(characterId);
  emit();
}

export function setTrace(trace: SkillTraceItem[]) {
  traceByCharacter = {
    ...traceByCharacter,
    [activeCharacterId]: trace.map(cloneTraceItem)
  };
  emit();
}

export function getTrace(): SkillTraceItem[] {
  return getTraceForCharacter(activeCharacterId);
}

export function getTraceForCharacter(characterId: string): SkillTraceItem[] {
  return (traceByCharacter[safeCharacterId(characterId)] ?? EMPTY_TRACE).map(cloneTraceItem);
}

export function clearTrace() {
  setTrace([]);
}

export function subscribeTrace(listener: TraceListener) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function useTrace(): SkillTraceItem[] {
  return useSyncExternalStore(subscribeTrace, getTraceSnapshot, getTraceSnapshot);
}

function emit() {
  listeners.forEach((listener) => listener());
}

function cloneTraceItem(item: SkillTraceItem): SkillTraceItem {
  return {
    ...item,
    summary: item.summary ? { ...item.summary } : undefined
  };
}

function getTraceSnapshot(): SkillTraceItem[] {
  return traceByCharacter[activeCharacterId] ?? EMPTY_TRACE;
}

function safeCharacterId(characterId: string): string {
  return characterId.trim() || "character_001";
}
