import { useId } from "react";

import { formatCount, formatRate } from "@/lib/format";

/**
 * 핵심 숫자 하나(docs/40 §1-3 "숫자가 주인공"): 숫자 + 단위 + 한 줄 설명.
 * 숫자는 lib/format.ts로만 표기한다. 값이 없으면(null) 숫자를 지어내지 않고 missingText를 쓴다(ADR-003)
 */
export type Stat =
  | { kind: "count"; value: number; unit: string }
  /** API가 주는 소수 문자열 비율(`"0.4340"`) */
  | { kind: "rate"; value: string };

function parts(stat: Stat): { number: string; unit: string } {
  if (stat.kind === "count") return { number: formatCount(stat.value), unit: stat.unit };
  const text = formatRate(stat.value);
  return { number: text.slice(0, -1), unit: "%" };
}

export function StatBlock({
  stat,
  description,
  missingText,
}: {
  stat: Stat | null;
  description: string;
  missingText: string;
}) {
  const id = useId();
  const shown = stat ? parts(stat) : null;
  return (
    <div role="group" aria-labelledby={id}>
      {shown ? (
        <p className="font-bold tabular-nums">
          <span data-part="number" className="text-3xl">
            {shown.number}
          </span>
          <span data-part="unit" className="ml-0.5 text-xl">
            {shown.unit}
          </span>
        </p>
      ) : (
        <p data-part="missing" className="text-muted text-xl font-bold">
          {missingText}
        </p>
      )}
      <p id={id} className="text-muted mt-0.5 text-sm">
        {description}
      </p>
    </div>
  );
}
