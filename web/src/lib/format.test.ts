import { describe, expect, it } from "vitest";

import { compactCount, formatAsof, formatDate, spokenCount } from "./format";

// pipeline/tests/test_numfmt.py 와 같은 입력·기대값
describe("spokenCount (numfmt.py 포팅)", () => {
  it.each([
    [845, "845"],
    [8850, "8천850"],
    [22400, "2만 2천4백"],
    [23300, "2만 3천3백"],
    [41274, "4만 1천3백"],
    [838699, "83만 9천"],
    [3490000, "349만"],
    [45470000, "4,547만"],
    [120000000, "1억 2천만"],
    [139840000, "1억 4천만"],
    [205000000, "2억 5백만"],
    [0, "0"],
  ])("%i → %s", (value, expected) => {
    expect(spokenCount(value)).toBe(expected);
  });

  it("음수는 받지 않는다", () => {
    expect(() => spokenCount(-1)).toThrow();
  });
});

describe("formatDate / formatAsof (Asia/Seoul)", () => {
  it("formatDate 는 서울 날짜 YYYY-MM-DD 를 준다", () => {
    // UTC 2026-12-14 21:30 = 서울 2026-12-15 06:30
    expect(formatDate("2026-12-14T21:30:00Z")).toBe("2026-12-15");
  });

  it("formatAsof 는 MM-DD HH:mm (서울)을 준다", () => {
    expect(formatAsof("2026-12-14T21:30:00Z")).toBe("12-15 06:30");
  });

  it("formatAsof 는 오프셋이 있는 문자열도 서울 시각으로 바꾼다", () => {
    expect(formatAsof("2026-12-15T06:30:00+09:00")).toBe("12-15 06:30");
  });
});

describe("compactCount (화면용 짧은 표기)", () => {
  it.each([
    [0, "0"],
    [999, "999"],
    [4200, "4,200"],
    [9999, "9,999"],
    [10_000, "1만"],
    [124_000, "12.4만"],
    [124_960, "12.5만"],
    [999_400, "99.9만"],
    [1_004_000, "100만"],
    [31_200_000, "3,120만"],
    [99_994_000, "9,999만"],
    [120_000_000, "1.2억"],
    [1_540_000_000, "15.4억"],
  ])("%d → %s", (n, expected) => {
    expect(compactCount(n)).toBe(expected);
  });

  it("음수는 거부한다", () => {
    expect(() => compactCount(-1)).toThrow();
  });
});
