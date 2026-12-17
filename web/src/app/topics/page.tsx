import { Suspense } from "react";

import { getSite } from "@/lib/data";

import { TopicsBrowser } from "./TopicsBrowser";

/** 주제 목록: 분야별 묶음 + 이름 검색(q). 지금 집계 중인 주제를 맨 위에 따로 보인다. */
export default function TopicsPage() {
  const site = getSite();
  return (
    <>
      <section className="border-b border-line bg-surface">
        <div className="mx-auto max-w-[1200px] px-6 py-10">
          <h1 className="font-serif text-3xl font-bold text-ink">주제</h1>
          <p className="mt-2 text-muted">
            {site.topics.length}개 주제를 분야별로 모았습니다. 지금 {site.topics.filter((t) => t.status === "active").length}개 주제를 집계하고, 준비 중인 주제는 차례로 엽니다.
          </p>
        </div>
      </section>
      <div className="mx-auto max-w-[1200px] px-6 py-10">
        <Suspense fallback={null}>
          <TopicsBrowser fields={site.fields} topics={site.topics} />
        </Suspense>
      </div>
    </>
  );
}
