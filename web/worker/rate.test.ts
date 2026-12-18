// @vitest-environment node
import { describe, expect, it } from "vitest";

import { hashIp, ipRateKey, kstDate, shiftDay } from "./rate";

describe("kstDate", () => {
  it("request_rate_kst_date_rolls_over_at_kst_midnight", () => {
    // 2026-12-10 14:59 UTC = 2026-12-10 23:59 KST
    expect(kstDate(new Date("2026-12-10T14:59:00Z"))).toBe("2026-12-10");
    // 2026-12-10 15:00 UTC = 2026-12-11 00:00 KST
    expect(kstDate(new Date("2026-12-10T15:00:00Z"))).toBe("2026-12-11");
  });
});

describe("shiftDay", () => {
  it("request_rate_shift_day_crosses_month_boundary", () => {
    expect(shiftDay("2026-12-11", -1)).toBe("2026-12-10");
    expect(shiftDay("2027-01-01", -1)).toBe("2026-12-31");
  });
});

describe("hashIp", () => {
  it("request_rate_hash_is_32_hex_and_depends_on_day_and_salt", async () => {
    const a = await hashIp("198.51.100.1", "2026-12-11", "salt");
    expect(a).toMatch(/^[0-9a-f]{32}$/);
    expect(await hashIp("198.51.100.1", "2026-12-11", "salt")).toBe(a);
    expect(await hashIp("198.51.100.1", "2026-12-12", "salt")).not.toBe(a);
    expect(await hashIp("198.51.100.1", "2026-12-11", "other")).not.toBe(a);
  });

  it("request_rate_hash_does_not_contain_ip", async () => {
    const h = await hashIp("198.51.100.9", "2026-12-11", "salt");
    expect(h.includes("198.51.100.9")).toBe(false);
  });
});

describe("ipRateKey", () => {
  it("request_rate_ipv6_short_and_expanded_share_64_key", () => {
    expect(ipRateKey("2001:db8::1")).toBe(ipRateKey("2001:db8:0:0:ffff::2"));
  });

  it("request_rate_ipv6_other_64_block_differs", () => {
    expect(ipRateKey("2001:db8:0:1::1")).not.toBe(ipRateKey("2001:db8::1"));
  });

  it("request_rate_ipv4_kept_as_is", () => {
    expect(ipRateKey("198.51.100.7")).toBe("198.51.100.7");
    expect(ipRateKey("198.51.100.8")).not.toBe(ipRateKey("198.51.100.7"));
  });

  it("request_rate_ipv6_malformed_kept_raw", () => {
    expect(ipRateKey("2001:::::1")).toBe("2001:::::1");
  });
});
