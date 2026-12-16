import type { PublicTag } from "@/lib/types";

/**
 * 본인 표현 태그(「본인 표현 · 여성」). 근거 문구는 마우스 올림 설명으로 붙는다.
 *
 * @param props.tag 공개 속성 한 개.
 */
export function SelfTag({ tag }: { tag: PublicTag }) {
  return (
    <span
      title={tag.evidence}
      className="inline-flex rounded-full bg-teal-soft px-2 py-0.5 text-xs font-medium text-teal"
    >
      본인 표현 · {tag.label}
    </span>
  );
}
