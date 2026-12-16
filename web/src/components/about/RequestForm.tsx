"use client";

import { useSearchParams } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Chip } from "@/components/Chip";

type Mode = "topic" | "exclude";
type Status = "idle" | "sending" | "done" | "error";

/** 입력 길이 상한(글자 수). */
const MAX = { topic: 100, conditions: 200, message: 500, channel: 200, reason: 500 } as const;

/**
 * 주제 요청 · 제외 요청 폼. 연락처는 받지 않는다. endpoint 가 없으면 보내기를 막는다(Worker 는 M8).
 *
 * @param props.endpoint 요청을 받을 주소(NEXT_PUBLIC_REQUEST_URL). 없으면 undefined.
 */
export function RequestForm({ endpoint }: { endpoint: string | undefined }) {
  const params = useSearchParams();
  const [mode, setMode] = useState<Mode>(params?.get("form") === "exclude" ? "exclude" : "topic");
  const [status, setStatus] = useState<Status>("idle");
  const enabled = Boolean(endpoint);

  /** 보내기: 입력값을 JSON 으로 묶어 endpoint 에 POST 한다. */
  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!endpoint) return;
    const data = Object.fromEntries(new FormData(event.currentTarget)) as Record<string, string>;
    const payload =
      mode === "topic"
        ? { kind: "topic", topic: data.topic, conditions: data.conditions ?? "", message: data.message ?? "" }
        : { kind: "exclude", channel: data.channel, reason: data.reason ?? "" };
    setStatus("sending");
    try {
      const res = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      setStatus(res.ok ? "done" : "error");
    } catch {
      setStatus("error");
    }
  }

  return (
    <div className="flex flex-col gap-5 rounded-[20px] border border-line bg-surface p-6">
      <div role="group" aria-label="요청 종류" className="flex flex-wrap gap-2">
        <Chip pressed={mode === "topic"} onClick={() => setMode("topic")}>
          주제 요청
        </Chip>
        <Chip pressed={mode === "exclude"} onClick={() => setMode("exclude")}>
          제외 요청
        </Chip>
      </div>

      <form key={mode} onSubmit={handleSubmit} className="flex flex-col gap-4">
        {mode === "topic" ? (
          <>
            <p className="font-bold text-ink">보고 싶은 주제가 있나요?</p>
            <Field id="req-topic" name="topic" label="주제" required maxLength={MAX.topic} placeholder="예: 긴 영상 등산" />
            <Field id="req-conditions" name="conditions" label="조건 (선택)" maxLength={MAX.conditions} placeholder="예: 구독자 1만 미만, 40대" />
            <TextArea id="req-message" name="message" label="더 하고 싶은 말 (선택)" maxLength={MAX.message} placeholder="연락처는 적지 말아 주세요" />
          </>
        ) : (
          <>
            <p className="font-bold text-ink">빼고 싶은 채널이 있나요?</p>
            <Field id="req-channel" name="channel" label="채널 주소" required maxLength={MAX.channel} placeholder="https://www.youtube.com/@..." />
            <TextArea id="req-reason" name="reason" label="이유 (선택)" maxLength={MAX.reason} placeholder="이유를 적어 주셔도 되고, 비워 두셔도 됩니다" />
          </>
        )}

        <button
          type="submit"
          disabled={!enabled || status === "sending"}
          className="self-start rounded-full bg-accent px-6 py-2.5 font-bold text-white hover:bg-accent-strong disabled:bg-line disabled:text-muted"
        >
          {enabled ? (status === "sending" ? "보내는 중" : "보내기") : "요청 접수는 곧 열립니다"}
        </button>
        <p role="status" className="text-sm text-muted">
          {status === "done" ? "보내 주셔서 고맙습니다. 검토 뒤 반영합니다." : null}
          {status === "error" ? "보내지 못했습니다. 잠시 뒤 다시 해 주세요." : null}
        </p>
      </form>

      <p className="text-sm text-muted">보낸 글은 공개되지 않습니다.</p>
    </div>
  );
}

/** 한 줄 입력 칸(라벨 연결). */
function Field({
  id,
  name,
  label,
  required = false,
  maxLength,
  placeholder,
}: {
  id: string;
  name: string;
  label: string;
  required?: boolean;
  maxLength: number;
  placeholder: string;
}) {
  return (
    <label htmlFor={id} className="flex flex-col gap-1.5 text-sm font-bold text-ink">
      {label}
      <input
        id={id}
        name={name}
        type="text"
        required={required}
        maxLength={maxLength}
        placeholder={placeholder}
        className="rounded-xl border border-line bg-bg px-4 py-2.5 text-sm font-normal"
      />
    </label>
  );
}

/** 여러 줄 입력 칸(라벨 연결). */
function TextArea({
  id,
  name,
  label,
  maxLength,
  placeholder,
}: {
  id: string;
  name: string;
  label: string;
  maxLength: number;
  placeholder: string;
}) {
  return (
    <label htmlFor={id} className="flex flex-col gap-1.5 text-sm font-bold text-ink">
      {label}
      <textarea
        id={id}
        name={name}
        rows={4}
        maxLength={maxLength}
        placeholder={placeholder}
        className="rounded-xl border border-line bg-bg px-4 py-2.5 text-sm font-normal"
      />
    </label>
  );
}
