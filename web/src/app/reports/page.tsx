/** 주간 리포트 목록. 첫 리포트가 나오기 전까지 빈 상태 글을 보인다. */
export default function ReportsPage() {
  return (
    <>
      <section className="border-b border-line bg-pink-soft">
        <div className="mx-auto max-w-[1200px] px-6 py-10">
          <h1 className="font-serif text-3xl font-bold text-ink">주간 리포트</h1>
          <p className="mt-2 text-muted">한 주 동안 새로 잡힌 채널, 소재 묶음, 주제별 화제를 정리합니다.</p>
        </div>
      </section>
      <div className="mx-auto max-w-[1200px] px-6 py-10">
        <p className="rounded-2xl border border-dashed border-pink bg-surface p-10 text-center text-lg font-bold text-ink">
          첫 주간 리포트는 준비 중입니다
        </p>
      </div>
    </>
  );
}
