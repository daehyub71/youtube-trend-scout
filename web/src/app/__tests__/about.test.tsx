import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(""),
}));

import AboutPage from "@/app/about/page";

describe("안내 · 요청 폼", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it("요청 주소가 없으면 보내기가 막히고 준비 중 문구가 보인다", () => {
    vi.stubEnv("NEXT_PUBLIC_REQUEST_URL", "");
    render(AboutPage());
    const button = screen.getByRole("button", { name: "요청 접수는 곧 열립니다" });
    expect(button).toBeDisabled();
  });

  it("요청 주소가 있으면 보내기 버튼이 켜진다", () => {
    vi.stubEnv("NEXT_PUBLIC_REQUEST_URL", "https://example.invalid/requests");
    vi.stubEnv("NEXT_PUBLIC_TURNSTILE_SITE_KEY", "0x-example");
    render(AboutPage());
    const button = screen.getByRole("button", { name: "보내기" });
    expect(button).toBeEnabled();
  });

  it("개인정보처리방침에 YouTube 약관과 Google 개인정보처리방침 링크가 있다", () => {
    const { container } = render(AboutPage());
    const privacy = container.querySelector("#privacy");
    expect(privacy).not.toBeNull();
    const hrefs = Array.from(privacy?.querySelectorAll("a") ?? []).map((a) => a.getAttribute("href"));
    expect(hrefs).toContain("https://www.youtube.com/t/terms");
    expect(hrefs).toContain("https://policies.google.com/privacy");
  });
});
