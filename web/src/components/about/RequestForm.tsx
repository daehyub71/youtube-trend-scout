"use client";

import { useSearchParams } from "next/navigation";
import { type FormEvent, useEffect, useRef, useState } from "react";

import { Chip } from "@/components/Chip";
import { validateDraft } from "@/lib/requestRules";

type Mode = "topic" | "exclude";
type Status = "idle" | "sending" | "done" | "error";

/** 입력 길이 상한(글자 수). 규칙 본문은 requestRules 가 맡고, 여기는 입력 칸 힌트다. */
const MAX = { topic: 100, conditions: 200, message: 500, channel: 200, reason: 500 } as const;

const TURNSTILE_SRC = "https://challenges.cloudflare.com/turnstile/v0/api.js";

/** Turnstile 전역(api.js 가 붙인다). 쓰는 칸만 적는다. */
interface TurnstileApi {
  render(
    el: HTMLElement,
    options: {
      sitekey: string;
      callback: (token: string) => void;
      "expired-callback": () => void;
      "error-callback": () => void;
    },
  ): string;
  reset(widgetId: string): void;
  remove(widgetId: string): void;
}

declare global {
  interface Window {
    turnstile?: TurnstileApi;
  }
}

/** api.js 를 한 번만 붙이고, 붙은 뒤 콜백을 부른다. */
function loadTurnstile(onReady: () => void): void {
  if (window.turnstile) {
    onReady();
    return;
  }
  const existing = document.querySelector<HTMLScriptElement>(`script[src="${TURNSTILE_SRC}"]`);
  if (existing) {
    existing.addEventListener("load", onReady, { once: true });
    return;
  }
  const script = document.createElement("script");
  script.src = TURNSTILE_SRC;
  script.async = true;
  script.defer = true;
  script.addEventListener("load", onReady, { once: true });
  document.head.appendChild(script);
}

/**
 * 주제 요청 · 제외 요청 폼. 연락처는 받지 않는다.
 * endpoint 나 siteKey 가 없으면 보내기를 막고 「곧 열립니다」를 띄운다.
 *
 * @param props.endpoint 요청을 받을 주소(NEXT_PUBLIC_REQUEST_URL). 없으면 undefined.
 * @param props.siteKey Turnstile 사이트 키(NEXT_PUBLIC_TURNSTILE_SITE_KEY). 없으면 undefined.
 */
export function RequestForm({ endpoint, siteKey }: { endpoint: string | undefined; siteKey: string | undefined }) {
  const params = useSearchParams();
  const [mode, setMode] = useState<Mode>(params?.get("form") === "exclude" ? "exclude" : "topic");
  const [status, setStatus] = useState<Status>("idle");
  const [notice, setNotice] = useState("");
  const [token, setToken] = useState("");
  const widgetRef = useRef<{ id: string } | null>(null);
  const captchaRef = useRef<HTMLDivElement>(null);
  const enabled = Boolean(endpoint && siteKey);

  // Turnstile 위젯을 명시적으로 그린다. 사이트 키가 있을 때만 붙인다.
  useEffect(() => {
    if (!siteKey || !captchaRef.current) return;
    let cancelled = false;
    loadTurnstile(() => {
      if (cancelled || !captchaRef.current || !window.turnstile || widgetRef.current) return;
      const id = window.turnstile.render(captchaRef.current, {
        sitekey: siteKey,
        callback: (value) => setToken(value),
        "expired-callback": () => setToken(""),
        "error-callback": () => setToken(""),
      });
      widgetRef.current = { id };
    });
    return () => {
      cancelled = true;
      if (widgetRef.current && window.turnstile) {
        window.turnstile.remove(widgetRef.current.id);
      }
      widgetRef.current = null;
    };
  }, [siteKey]);

  /** 보내기: 글을 먼저 검사하고, 토큰을 붙여 endpoint 에 POST 한다. */
  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!endpoint) return;
    const data = Object.fromEntries(new FormData(event.currentTarget)) as Record<string, string>;
    const draft =
      mode === "topic"
        ? { kind: "topic", topic: data.topic ?? "", conditions: data.conditions ?? "", message: data.message ?? "" }
        : { kind: "exclude", channel: data.channel ?? "", reason: data.reason ?? "" };
    const checked = validateDraft(draft);
    if (!checked.ok) {
      setStatus("error");
      setNotice(checked.message);
      return;
    }
    if (!token) {
      setStatus("error");
      setNotice("확인을 마친 뒤 보내 주세요.");
      return;
    }
    setStatus("sending");
    setNotice("");
    try {
      const res = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...draft, token }),
      });
      if (res.ok) {
        setStatus("done");
        setNotice("보내 주셔서 고맙습니다. 검토 뒤 반영합니다.");
      } else {
        const body = (await res.json().catch(() => ({}))) as { error?: string };
        setStatus("error");
        setNotice(errorNotice(res.status, body.error));
      }
    } catch {
      setStatus("error");
      setNotice("보내지 못했습니다. 잠시 뒤 다시 해 주세요.");
    }
    // 확인 토큰은 한 번만 쓸 수 있으므로 다시 받는다.
    setToken("");
    if (widgetRef.current && window.turnstile) window.turnstile.reset(widgetRef.current.id);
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

        {siteKey ? <div ref={captchaRef} aria-label="사람 확인" /> : null}

        <button
          type="submit"
          disabled={!enabled || status === "sending"}
          className="self-start rounded-full bg-accent px-6 py-2.5 font-bold text-white hover:bg-accent-strong disabled:bg-line disabled:text-muted"
        >
          {enabled ? (status === "sending" ? "보내는 중" : "보내기") : "요청 접수는 곧 열립니다"}
        </button>
        <p role="status" className="text-sm text-muted">
          {notice}
        </p>
      </form>

      <p className="text-sm text-muted">보낸 글은 공개되지 않습니다.</p>
    </div>
  );
}

/** 서버 응답을 사람이 읽을 한 줄로. 상태 번호와 오류 이름만 본다. */
function errorNotice(status: number, error: string | undefined): string {
  if (status === 429) return "잠시 뒤 다시 해 주세요.";
  if (error === "forbidden_content") return "연락처나 링크는 적을 수 없습니다. 빼고 다시 보내 주세요.";
  if (error === "verify") return "사람 확인에 실패했습니다. 확인을 다시 해 주세요.";
  return "보내지 못했습니다. 잠시 뒤 다시 해 주세요.";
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
