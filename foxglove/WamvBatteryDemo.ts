// Архив прежней раскладки. В рабочей раскладке батарею рассчитывает Gazebo.
import type { Input } from "./types.ts";

export const inputs = ["/wamv/pose"];
export const output = "/foxglove_script/wamv_battery_demo";

type Demo = { soc_pct: number; current_a: number };

// Учебный цикл. Из Gazebo берём только время, показаний батареи в /wamv/pose нет.
export default function script(event: Input<"/wamv/pose">): Demo | undefined {
  const { sim_s } = event.message as unknown as { sim_s: number };
  if (!Number.isFinite(sim_s) || sim_s < 0) return;

  const t = sim_s % 30;
  const capacityAh = 40;
  const timeScale = 60;
  const initialPct = 80;

  // Отрицательный ток разряжает батарею. Положительный заряжает.
  // Интеграл тока от начала цикла сохраняет результат при пропуске кадров.
  let currentA = 0;
  let ampSeconds = 0;
  if (t < 12) {
    currentA = -8;
    ampSeconds = -8 * t;
  } else if (t < 14) {
    ampSeconds = -96;
  } else if (t < 18) {
    currentA = 12;
    ampSeconds = -96 + 12 * (t - 14);
  } else if (t < 26) {
    // За восемь секунд ток плавно падает с 12 А до нуля.
    const remaining = 26 - t;
    currentA = 1.5 * remaining;
    ampSeconds = -0.5 * currentA * remaining;
  }

  return {
    soc_pct: initialPct + (100 * ampSeconds * timeScale) / (3600 * capacityAh),
    current_a: currentA,
  };
}
