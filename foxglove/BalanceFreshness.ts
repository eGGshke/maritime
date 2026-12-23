import type { Input } from "./types.ts";

export const inputs = [
  "/training/boat",
  "/training/balance",
];

export const output =
  "/foxglove_script/balance_freshness";

type Output = {
  elapsed_s: number;
  age_ms: number;
  stale: boolean;
};

const timeoutMs = 500;

let lastBalanceMs: number | undefined;
let previousTimeMs: number | undefined;

export default function script(
  event: Input<"/training/boat"> |
         Input<"/training/balance">
): Output | undefined {

  const nowMs = Math.round(
    event.message.elapsed_s * 1000
  );

  // Обработка перемотки записи назад
  if (
    previousTimeMs !== undefined &&
    nowMs < previousTimeMs
  ) {
    lastBalanceMs = undefined;
  }

  previousTimeMs = nowMs;

  // Получили новое сообщение балансировщика
  if (event.topic === "/training/balance") {
    lastBalanceMs = nowMs;
  }

  // Ожидаем первое измерение
  if (lastBalanceMs === undefined) {
    return;
  }

  const ageMs = nowMs - lastBalanceMs;

  return {
    elapsed_s: event.message.elapsed_s,
    age_ms: ageMs,
    stale: ageMs > timeoutMs,
  };
}
