import { describe, expect, it } from "vitest";

import { thumbUrl } from "./thumb";

describe("thumbUrl", () => {
  it("기본은 mqdefault 미리보기 그림 주소", () => {
    expect(thumbUrl("fakeVid0001")).toBe("https://i.ytimg.com/vi/fakeVid0001/mqdefault.jpg");
  });

  it("크기를 고를 수 있다", () => {
    expect(thumbUrl("fakeVid0001", "hqdefault")).toBe("https://i.ytimg.com/vi/fakeVid0001/hqdefault.jpg");
  });
});
