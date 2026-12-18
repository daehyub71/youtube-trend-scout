import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import PrivacyPage from "@/app/privacy/page";
import TermsPage from "@/app/terms/page";
import { Footer } from "@/components/Footer";

/** 문서 안 모든 링크 주소(내부 링크는 next/link 가 끝 「/」를 떼므로 떼고 비교한다). */
function hrefs(container: HTMLElement): string[] {
  return Array.from(container.querySelectorAll("a")).map((a) =>
    (a.getAttribute("href") ?? "").replace(/^(\/[^?#]*?)\/(?=$|[?#])/, "$1"),
  );
}

describe("개인정보처리방침 · 이용약관 (API 심사 요건)", () => {
  it("개인정보처리방침은 YouTube API 서비스 사용을 밝히고 YouTube 약관 · Google 방침에 링크한다(한국어 · 영어)", () => {
    const { container } = render(PrivacyPage());
    expect(screen.getByRole("heading", { level: 1, name: "개인정보처리방침" })).toBeInTheDocument();
    expect(container.textContent).toContain("YouTube API 서비스");
    expect(container.textContent).toContain("uses YouTube API Services");
    const links = hrefs(container);
    expect(links.filter((h) => h === "https://www.youtube.com/t/terms").length).toBeGreaterThanOrEqual(2);
    expect(links.filter((h) => h === "https://policies.google.com/privacy").length).toBeGreaterThanOrEqual(2);
  });

  it("개인정보처리방침에 삭제 기간(30일)과 연락 방법(요청 폼)이 있다", () => {
    const { container } = render(PrivacyPage());
    expect(container.textContent).toContain("30일");
    expect(container.textContent).toContain("deleted after 30 days");
    expect(hrefs(container)).toContain("/about#request");
  });

  it("이용약관은 YouTube 서비스 약관 동의와 자체 집계 구분을 밝힌다", () => {
    const { container } = render(TermsPage());
    expect(container.textContent).toContain("agree to be bound by the");
    expect(container.textContent).toContain("generated independently by this site");
    expect(hrefs(container)).toContain("https://www.youtube.com/t/terms");
  });

  it("바닥글에 개인정보처리방침 · 이용약관 링크가 있다", () => {
    const { container } = render(Footer());
    const links = hrefs(container);
    expect(links).toContain("/privacy");
    expect(links).toContain("/terms");
  });
});
