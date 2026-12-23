import type { Input } from "./types.ts";

export const inputs = ["/training/balance"];
export const output = "/foxglove_script/balance";

type Output = {
  elapsed_s: number;
  sample_id: number;
  min_cell: number;
  min_v: number;
  max_v: number;
  spread_mv: number;
  missed: number;
};

let previousId: number | undefined;

export default function script(
  event: Input<"/training/balance">
): Output {
  const { elapsed_s, sample_id, cell_v } = event.message;

  const min = Math.min(...cell_v);
  const max = Math.max(...cell_v);

  const missed = previousId === undefined
    ? 0
    : Math.max(0, sample_id - previousId - 1);

  previousId = sample_id;

  return {
    elapsed_s,
    sample_id,
    min_cell: cell_v.indexOf(min) + 1,
    min_v: min,
    max_v: max,
    spread_mv: Math.round((max - min) * 1000),
    missed,
  };
}
