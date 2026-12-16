import Link from "next/link";

/** 없는 주소 안내. */
export default function NotFound() {
  return (
    <section className="mx-auto max-w-[1200px] px-6 py-20">
      <h1 className="font-serif text-3xl font-bold">페이지를 찾지 못했습니다</h1>
      <p className="mt-3 text-muted">주소를 확인하거나 주제에서 다시 골라 주세요.</p>
      <Link href="/" className="mt-6 inline-flex rounded-full bg-accent px-5 py-2.5 font-bold text-white">
        처음 화면으로
      </Link>
    </section>
  );
}
