import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function pct(value: number, decimals = 0): string {
  return `${(value * 100).toFixed(decimals)}%`;
}

export function per90(value: number, decimals = 2): string {
  return value.toFixed(decimals);
}

export function scoreColor(score: number): string {
  if (score >= 75) return "text-emerald-400";
  if (score >= 55) return "text-amber-400";
  return "text-red-400";
}

export function scoreBg(score: number): string {
  if (score >= 75) return "bg-emerald-500/20 border-emerald-500/40";
  if (score >= 55) return "bg-amber-500/20 border-amber-500/40";
  return "bg-red-500/20 border-red-500/40";
}

export function scoreRing(score: number): string {
  if (score >= 75) return "stroke-emerald-400";
  if (score >= 55) return "stroke-amber-400";
  return "stroke-red-400";
}
