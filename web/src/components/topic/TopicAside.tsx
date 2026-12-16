// 주제 화면 오른쪽 칸 세 장. 내용은 M7 에서 들어온다 — 지금은 차분한 빈 상태만 보인다(숫자 · 글을 지어내지 않는다).
const CARDS = ["왜 뜨는지", "소재 묶음", "유튜브 밖 신호"] as const;

/** 주제 화면 오른쪽 빈 카드 세 장. 서버에서 그린다. */
export function TopicAside() {
  return (
    <div className="flex flex-col gap-4">
      {CARDS.map((title) => (
        <section key={title} className="rounded-2xl border border-line bg-surface p-5">
          <h2 className="font-serif text-lg font-bold text-ink">{title}</h2>
          <p className="mt-2 text-sm text-muted">이번 주 내용을 준비하고 있습니다</p>
        </section>
      ))}
    </div>
  );
}
