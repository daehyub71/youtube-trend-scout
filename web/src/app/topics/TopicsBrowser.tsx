"use client";

import { useSearchParams } from "next/navigation";

import { TopicCard } from "@/components/TopicCard";
import type { FieldEntry, TopicEntry } from "@/lib/types";

/**
 * 주제 목록(분야별 묶음). 주소의 q 값으로 주제 이름을 거른다(대소문자 무시, 공백 무시).
 *
 * @param props.fields 분야 목록(표시 순서).
 * @param props.topics 전체 주제 목록.
 */
export function TopicsBrowser({ fields, topics }: { fields: FieldEntry[]; topics: TopicEntry[] }) {
  const params = useSearchParams();
  const q = (params?.get("q") ?? "").trim();
  const needle = q.toLowerCase();
  const visible = needle ? topics.filter((t) => t.label.toLowerCase().includes(needle)) : topics;

  return (
    <div className="flex flex-col gap-10">
      <form action="/topics/" method="get" role="search" className="flex flex-wrap gap-2">
        <label htmlFor="topic-search" className="sr-only">
          주제 이름 검색
        </label>
        <input
          id="topic-search"
          name="q"
          type="search"
          defaultValue={q}
          placeholder="주제 이름으로 찾기"
          className="w-full max-w-sm rounded-full border border-line bg-surface px-4 py-2 text-sm"
        />
        <button type="submit" className="rounded-full bg-ink px-5 py-2 text-sm font-bold text-bg">
          찾기
        </button>
      </form>

      {visible.length === 0 ? (
        <p className="rounded-2xl border border-line bg-surface p-6 text-muted">「{q}」에 맞는 주제가 없습니다.</p>
      ) : null}

      {needle || !topics.some((t) => t.status === "active") ? null : (
        <section aria-labelledby="field-active" className="flex flex-col gap-4 rounded-[20px] border border-line bg-pink-soft p-5">
          <h2 id="field-active" className="font-serif text-xl font-bold text-ink">
            지금 집계 중
          </h2>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {topics
              .filter((t) => t.status === "active")
              .map((topic) => (
                <TopicCard key={topic.key} topic={topic} />
              ))}
          </div>
        </section>
      )}

      {fields.map((field) => {
        // 집계 중 묶음에 이미 보인 주제는 검색이 아닐 때 분야 묶음에서 뺀다.
        const inField = visible.filter((t) => t.field === field.key && (needle !== "" || t.status !== "active"));
        if (inField.length === 0) return null;
        return (
          <section key={field.key} aria-labelledby={`field-${field.key}`} className="flex flex-col gap-4">
            <h2 id={`field-${field.key}`} className="font-serif text-xl font-bold text-ink">
              {field.label}
            </h2>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {inField.map((topic) => (
                <TopicCard key={topic.key} topic={topic} />
              ))}
            </div>
          </section>
        );
      })}
    </div>
  );
}
