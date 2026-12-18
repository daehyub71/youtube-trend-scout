import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { RequestForm } from "./RequestForm";

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(),
}));

describe("RequestForm", () => {
  it("request_form_disabled_when_endpoint_missing", () => {
    render(<RequestForm endpoint={undefined} siteKey="0x-example" />);
    const button = screen.getByRole("button", { name: "요청 접수는 곧 열립니다" });
    expect(button).toBeDisabled();
  });

  it("request_form_disabled_when_site_key_missing", () => {
    render(<RequestForm endpoint="https://request.example/api/request" siteKey={undefined} />);
    expect(screen.getByRole("button", { name: "요청 접수는 곧 열립니다" })).toBeDisabled();
  });

  it("request_form_shows_rule_message_and_does_not_send", () => {
    const fetchSpy = vi.fn();
    vi.stubGlobal("fetch", fetchSpy);
    render(<RequestForm endpoint="https://request.example/api/request" siteKey="0x-example" />);
    fireEvent.change(screen.getByLabelText("주제"), { target: { value: "010-1234-5678" } });
    fireEvent.submit(screen.getByRole("button", { name: /보내기|요청 접수/ }).closest("form") as HTMLFormElement);
    expect(screen.getByRole("status").textContent).toContain("전화번호는 넣을 수 없습니다");
    expect(fetchSpy).not.toHaveBeenCalled();
    vi.unstubAllGlobals();
  });
});
