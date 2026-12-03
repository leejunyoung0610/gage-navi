import { BAND_TEXT, TEXT, needsRoundingNote, rateText, type ClosureRate } from "@/lib/regions";

/**
 * 3년 내 폐업률 한 값: 비율 + "(95% 신뢰구간 a~b%)" + 구간 이름 + 반올림 각주 (docs/40 §4.1·§6).
 * 구간 이름은 늘 비율과 함께 글자로 쓴다(색만으로 전하지 않는다)
 */
export function RateText({
  closure,
  seoul,
  size = "base",
  compact = false,
}: {
  closure: ClosureRate | null;
  /** 반올림 각주를 정할 서울 값. 서울 자신이면 `null` */
  seoul: ClosureRate | null;
  size?: "base" | "large";
  /** 좁은 자리(시트 접힘): 신뢰구간·구간 이름을 작은 글씨로 줄을 바꿔 쓴다 */
  compact?: boolean;
}) {
  const text = rateText(closure);
  if (text.kind === "insufficient")
    return <span className="font-semibold">{TEXT.insufficient}</span>;
  if (text.kind === "notYet") return <span className="font-semibold">{TEXT.notYet}</span>;
  return (
    <span>
      <span
        className={size === "large" ? "text-2xl font-bold tabular-nums" : "font-bold tabular-nums"}
      >
        {text.rate}
      </span>{" "}
      <span className={`text-muted whitespace-nowrap ${compact ? "block text-xs" : "text-sm"}`}>
        {text.ci}
      </span>
      {text.band ? (
        <span className={`block font-semibold ${compact ? "text-xs" : "text-sm"}`}>
          {BAND_TEXT[text.band].label}
        </span>
      ) : null}
      {needsRoundingNote(closure, seoul) ? (
        <span className="text-muted block text-xs">{TEXT.roundingNote}</span>
      ) : null}
    </span>
  );
}
