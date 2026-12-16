/** 수락 전 안내 띠(라벤더). 순위가 아직 없다는 사실만 말한다(DESIGN §2). */
export function BeforeNotice() {
  return (
    <p role="note" className="rounded-xl bg-lavender-soft px-4 py-3 text-sm text-ink">
      순위는 데이터 정책 확인 뒤 공개됩니다
    </p>
  );
}
