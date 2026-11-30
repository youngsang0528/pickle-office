#!/usr/bin/env python3
"""data.json -> index.html 의 내장 fallback 데이터 동기화.

아침 브리핑이 data.json 을 갱신한 뒤 이 스크립트를 실행하면,
인터넷이 없거나 file:// 로 열었을 때도 최신 내용이 보입니다.

    python3 tools/sync_fallback.py [--check]

--check 는 파일을 쓰지 않고 어긋났는지만 확인합니다 (어긋나면 종료코드 1).
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data.json"
INDEX = ROOT / "index.html"
PATTERN = re.compile(
    r'(<script id="fallback-data" type="application/json">)(.*?)(</script>)',
    re.S,
)


def main() -> int:
    check_only = "--check" in sys.argv[1:]
    data = json.loads(DATA.read_text(encoding="utf-8"))
    payload = json.dumps(data, ensure_ascii=False, indent=1)
    html = INDEX.read_text(encoding="utf-8")

    match = PATTERN.search(html)
    if not match:
        print("index.html 에서 fallback-data 블록을 찾지 못했습니다", file=sys.stderr)
        return 2

    current = match.group(2).strip()
    if current == payload.strip():
        print("이미 최신입니다")
        return 0

    if check_only:
        print("fallback 데이터가 data.json 과 다릅니다", file=sys.stderr)
        return 1

    new_html = html[: match.start(2)] + "\n" + payload + "\n" + html[match.end(2):]
    INDEX.write_text(new_html, encoding="utf-8")
    print("index.html fallback 갱신 완료 (%d bytes)" % len(payload.encode("utf-8")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
