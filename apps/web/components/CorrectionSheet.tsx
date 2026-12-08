"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { CorrectionError, submitCorrection, type CorrectionIn } from "@/lib/place";
import { correctionChoices, type CorrectionChoice, type TimelineRecord } from "@/lib/timeline";

/** 정정 요청 본문 검증 (docs/30 §2 `corrections`: 메시지 1~1,000자) */
export const MESSAGE_MAX_LENGTH = 1000;
const messageSchema = z.string().trim().min(1).max(MESSAGE_MAX_LENGTH);

const KINDS: { value: CorrectionIn["kind"]; label: string }[] = [
  { value: "wrong_info", label: "정보가 틀렸어요" },
  { value: "remove_request", label: "기록을 내려 주세요" },
  { value: "other", label: "기타" },
];

const TEXT = {
  title: "정보 정정 요청",
  recordLabel: "어느 기록인가요?",
  wholeFloor: "특정 기록이 아니에요(이 층 전체)",
  wholePlace: "특정 기록이 아니에요(이 필지 전체)",
  // 처리 기한·결과 통지: docs/60 §3 (2026-12-03 사용자 결정, T-115). 약관 제5조와 같은 뜻
  privacy:
    "연락처 같은 개인정보는 적지 말아 주세요. 받은 날부터 7일 안에 처리하는 것을 목표로 해요. 결과는 따로 알려 드리지 못해요. 숨기기로 하면 그 기록이 화면에서 사라져요.",
  messageLabel: "무엇이 잘못됐나요?",
  messageRequired: "내용을 적어 주세요.",
  messageTooLong: `${MESSAGE_MAX_LENGTH.toLocaleString("ko-KR")}자까지 적을 수 있어요.`,
  submit: "보내기",
  sending: "보내는 중이에요",
  close: "닫기",
  done: "정정 요청을 받았어요. 확인한 뒤 반영할게요.",
  rateLimited: "요청이 많아요. 잠시 후 다시 시도해 주세요.",
  failed: "요청을 보내지 못했어요. 잠시 후 다시 시도해 주세요.",
} as const;

type Open = () => void;
const CorrectionContext = createContext<Open | null>(null);

/** 정정 요청 시트를 여는 함수. 시트 밖(제공자 없음)에서는 `null` — 버튼을 그리지 않는다 */
export function useCorrection(): Open | null {
  return useContext(CorrectionContext);
}

/**
 * 이 필지(·층)의 정정 요청 시트를 아래 컴포넌트에 연결한다 (docs/40 §4.4-6).
 * `records`는 시트의 "어느 기록인가요?" 항목 — 목록과 같은 순서의 이 페이지 기록 전부(T-108).
 * 목록에 넘기는 배열과 같은 것을 넘긴다(서버 페이로드에서 한 번만 실린다). 글자는 시트를 열 때 만든다
 */
export function CorrectionProvider({
  pnu,
  floor,
  records,
  dataAsOf,
  children,
}: {
  pnu: string;
  floor: string | null;
  records: readonly TimelineRecord[];
  dataAsOf: string;
  children: ReactNode;
}) {
  const [isOpen, setOpen] = useState(false);
  const opener = useRef<HTMLElement | null>(null);
  const open = useCallback<Open>(() => {
    opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setOpen(true);
  }, []);
  const close = useCallback(() => {
    setOpen(false);
    opener.current?.focus();
  }, []);
  return (
    <CorrectionContext.Provider value={open}>
      {children}
      {isOpen && (
        <CorrectionSheet
          pnu={pnu}
          floor={floor}
          choices={correctionChoices(records, dataAsOf)}
          onClose={close}
        />
      )}
    </CorrectionContext.Provider>
  );
}

/** "정보가 잘못됐나요?" 버튼 */
export function CorrectionButton() {
  const open = useCorrection();
  if (!open) return null;
  return (
    <button
      type="button"
      className="border-line bg-raised text-muted hover:border-brand-hover hover:text-ink min-h-touch w-full rounded-lg border px-3 text-sm font-medium"
      onClick={() => open()}
    >
      정보가 잘못됐나요?
    </button>
  );
}

interface FormValues {
  /** 고른 기록의 `record_id`, 빈 문자열이면 특정 기록이 아님 */
  recordId: string;
  kind: CorrectionIn["kind"];
  message: string;
}

type Status = "editing" | "done" | "rate_limited" | "failed";

function CorrectionSheet({
  pnu,
  floor,
  choices,
  onClose,
}: {
  pnu: string;
  floor: string | null;
  choices: readonly CorrectionChoice[];
  onClose: () => void;
}) {
  const titleId = useId();
  const recordSelectId = useId();
  const messageId = useId();
  const errorId = useId();
  const panel = useRef<HTMLDivElement>(null);
  const [status, setStatus] = useState<Status>("editing");
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({ defaultValues: { recordId: "", kind: "wrong_info", message: "" } });

  useEffect(() => {
    panel.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  const onSubmit = async (values: FormValues) => {
    const body: CorrectionIn = { kind: values.kind, message: values.message.trim() };
    // 층 페이지에서 고른 기록이면 층·기록을 함께 보낸다. 층 미상 기록은 층 없이 기록만
    if (floor !== null) body.floor = floor;
    if (values.recordId !== "") body.record_id = Number(values.recordId);
    try {
      await submitCorrection(pnu, body);
      setStatus("done");
    } catch (error) {
      setStatus(
        error instanceof CorrectionError && error.status === 429 ? "rate_limited" : "failed",
      );
    }
  };

  const messageError = errors.message?.message;

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/40" onClick={onClose}>
      <div
        ref={panel}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        className="max-w-page max-h-[90dvh] w-full overflow-y-auto rounded-t-2xl bg-raised p-4"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-2">
          <h2 id={titleId} className="text-xl font-bold">
            {TEXT.title}
          </h2>
          <button type="button" className="min-h-touch px-2 underline" onClick={onClose}>
            {TEXT.close}
          </button>
        </div>
        {status === "done" ? (
          <p role="status" className="mt-4">
            {TEXT.done}
          </p>
        ) : (
          <form className="mt-3 space-y-3" noValidate onSubmit={handleSubmit(onSubmit)}>
            {choices.length > 0 && (
              <div>
                <label htmlFor={recordSelectId} className="font-bold">
                  {TEXT.recordLabel}
                </label>
                <select
                  id={recordSelectId}
                  className="border-line min-h-touch mt-1 w-full rounded-lg border bg-raised px-2"
                  {...register("recordId")}
                >
                  <option value="">{floor === null ? TEXT.wholePlace : TEXT.wholeFloor}</option>
                  {choices.map((choice) => (
                    <option key={choice.recordId} value={String(choice.recordId)}>
                      {choice.label}
                    </option>
                  ))}
                </select>
              </div>
            )}
            <fieldset>
              <legend className="font-bold">요청 종류</legend>
              {KINDS.map((kind) => (
                <label key={kind.value} className="min-h-touch flex items-center gap-2">
                  <input type="radio" value={kind.value} {...register("kind")} />
                  {kind.label}
                </label>
              ))}
            </fieldset>
            <div>
              <label htmlFor={messageId} className="font-bold">
                {TEXT.messageLabel}
              </label>
              <p className="text-muted text-sm">{TEXT.privacy}</p>
              <textarea
                id={messageId}
                rows={4}
                aria-invalid={messageError ? true : undefined}
                aria-describedby={messageError ? errorId : undefined}
                className="border-line mt-1 w-full rounded-lg border p-3"
                {...register("message", {
                  validate: (value) => {
                    const result = messageSchema.safeParse(value);
                    if (result.success) return true;
                    return value.trim().length === 0 ? TEXT.messageRequired : TEXT.messageTooLong;
                  },
                })}
              />
              {messageError && (
                <p id={errorId} className="text-sm text-danger">
                  {messageError}
                </p>
              )}
            </div>
            {status === "rate_limited" && <p role="alert">{TEXT.rateLimited}</p>}
            {status === "failed" && <p role="alert">{TEXT.failed}</p>}
            <button
              type="submit"
              disabled={isSubmitting}
              className="bg-brand min-h-touch w-full rounded-lg px-3 font-bold text-raised"
            >
              {isSubmitting ? TEXT.sending : TEXT.submit}
            </button>
          </form>
        )}
      </div>
    </div>
  );
}
