import type { Input } from "./types.ts";

export const inputs = ["/wamv/pose"];
export const output = "/foxglove_script/wamv_motion";

type Pose = {
  sim_s: number;
  x_m: number;
  y_m: number;
  z_m: number;
  yaw_deg: number;
};

type Motion = {
  speed_xy_mps: number;
  speed_z_mps: number;
  yaw_rate_dps: number;
};

let previous: Pose | undefined;

export default function script(event: Input<"/wamv/pose">): Motion | undefined {
  // Мост передаёт JSON без описания полей. Проверяем данные перед расчётом.
  const pose = event.message as unknown as Pose;
  if (![pose.sim_s, pose.x_m, pose.y_m, pose.z_m, pose.yaw_deg].every(Number.isFinite)) {
    previous = undefined;
    return;
  }

  const prev = previous;
  previous = pose;
  if (!prev) return;

  // Используем секунды Gazebo. После сброса времени или разрыва начинаем новую пару.
  const dt = pose.sim_s - prev.sim_s;
  if (dt <= 0 || dt > 0.5) return;

  const dx = pose.x_m - prev.x_m;
  const dy = pose.y_m - prev.y_m;
  // При переходе через ±180° выбираем кратчайший поворот.
  const dyaw = ((pose.yaw_deg - prev.yaw_deg + 540) % 360) - 180;
  return {
    speed_xy_mps: Math.hypot(dx, dy) / dt,
    speed_z_mps: (pose.z_m - prev.z_m) / dt,
    yaw_rate_dps: dyaw / dt,
  };
}
