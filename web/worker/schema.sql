-- 주제 · 제외 요청 D1 스키마. 연락처 · IP 원문 · User-Agent 는 저장하지 않는다.
-- 요청은 공개하지 않는다(목록 API 없음). 관리는 scripts/requests_admin.py 로만 한다.
CREATE TABLE IF NOT EXISTS requests (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL, -- topic | exclude
  topic TEXT,
  conditions TEXT,
  message TEXT,
  channel TEXT,
  reason TEXT,
  created_at TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'new' -- new | done | hidden
);
CREATE INDEX IF NOT EXISTS idx_requests_status_created ON requests(status, created_at DESC);
-- 남용 막기용 횟수. ip_hash 는 소금 섞은 해시이고, 전체 한도 줄의 키는 '*' 이다.
CREATE TABLE IF NOT EXISTS request_rate (
  day TEXT NOT NULL,
  ip_hash TEXT NOT NULL,
  n INTEGER NOT NULL,
  PRIMARY KEY(day, ip_hash)
);
