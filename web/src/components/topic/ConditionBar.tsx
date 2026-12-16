"use client";

// 주제 화면 조건 칩 줄. 상태는 주소 쿼리에 있다(F2) — 칩을 누르면 router.replace 로 주소만 바뀐다.
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";

import { Chip } from "@/components/Chip";
import { type AvailableChips, type Conditions, parseConditions, toQuery } from "@/lib/filter";

const SUBS_LABEL: Record<string, string> = {
  lt1: "구독자 1만 미만",
  "1to10": "1~10만",
  gte10: "10만+",
};

/** 칩 한 개가 가리키는 조건 변화. 같은 칩을 다시 누르면 그 조건을 푼다. */
export function toggleCondition(
  conditions: Conditions,
  change: { kind: "subs"; value: "lt1" | "1to10" | "gte10" }
    | { kind: "flag"; flag: "fresh" | "longForm" | "rising" }
    | { kind: "attr"; attr: "gender" | "age" | "group"; value: string },
): Conditions {
  const next: Conditions = { ...conditions };
  if (change.kind === "subs") {
    next.subs = conditions.subs === change.value ? undefined : change.value;
  } else if (change.kind === "flag") {
    next[change.flag] = conditions[change.flag] ? undefined : true;
  } else {
    next[change.attr] = conditions[change.attr] === change.value ? undefined : change.value;
  }
  return next;
}

/**
 * 주제 화면 고정 칩 줄. 구독자 규모(한 개만), 플래그 칩, 본인 표현 칩을 보인다.
 *
 * @param props.chips 데이터에 있는 칩 묶음(filter.ts availableChips).
 */
export function ConditionBar({ chips }: { chips: AvailableChips }) {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const conditions = parseConditions(new URLSearchParams(searchParams.toString()));

  const go = (next: Conditions) => {
    const query = toQuery(next);
    router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false });
  };

  const chipClass = "whitespace-nowrap text-sm";

  return (
    <div className="sticky top-0 z-10 border-b border-line bg-bg/95 backdrop-blur">
      <div
        role="group"
        aria-label="조건 칩"
        className="mx-auto flex max-w-[1200px] items-center gap-2 overflow-x-auto px-6 py-3.5 md:flex-wrap"
      >
        {chips.subs.map((bucket) => (
          <Chip
            key={bucket}
            pressed={conditions.subs === bucket}
            className={chipClass}
            onClick={() => go(toggleCondition(conditions, { kind: "subs", value: bucket }))}
          >
            {SUBS_LABEL[bucket]}
          </Chip>
        ))}
        {chips.fresh ? (
          <Chip
            pressed={!!conditions.fresh}
            className={chipClass}
            onClick={() => go(toggleCondition(conditions, { kind: "flag", flag: "fresh" }))}
          >
            신생 채널
          </Chip>
        ) : null}
        {chips.longForm ? (
          <Chip
            pressed={!!conditions.longForm}
            className={chipClass}
            onClick={() => go(toggleCondition(conditions, { kind: "flag", flag: "longForm" }))}
          >
            긴 영상 중심
          </Chip>
        ) : null}
        {chips.rising ? (
          <Chip
            pressed={!!conditions.rising}
            className={chipClass}
            onClick={() => go(toggleCondition(conditions, { kind: "flag", flag: "rising" }))}
          >
            최근 급성장
          </Chip>
        ) : null}
        {(["gender", "age", "group"] as const).flatMap((attr) =>
          chips[attr].map((option) => (
            <Chip
              key={`${attr}-${option.value}`}
              pressed={conditions[attr] === option.value}
              className={chipClass}
              onClick={() =>
                go(toggleCondition(conditions, { kind: "attr", attr, value: option.value }))
              }
            >
              {`${option.label} · 본인 표현`}
            </Chip>
          )),
        )}
        <Link href={pathname} scroll={false} className="ml-1 whitespace-nowrap text-sm text-teal hover:text-ink">
          조건 지우기
        </Link>
      </div>
    </div>
  );
}
