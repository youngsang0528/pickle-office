#!/usr/bin/env python3
"""핫스팟 5개 검증: 홈(390x844 · 320x568) + 핀 시트 + fallback/빈 데이터 시나리오.

    python3 pickle-office/tools/verify_pins.py [출력폴더]

- 로컬 http 서버를 띄워 data.json(서버 모드)으로 검증하고,
  data.json 요청을 막아 내장 fallback 모드도 함께 확인합니다.
- 헤더 타이틀(노영상 비서실)·원숭이 얼굴 아이콘·하단 'To-do list' 탭 한 줄 표시,
  증시 요약 핀 시트까지 확인합니다.
- 콘솔 에러가 있으면 종료코드 1.
"""
import functools
import http.server
import json
import pathlib
import socketserver
import sys
import threading

PORT = 8932
ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "/workspace/downloads")

PIN_LABELS = ["오늘 브리핑", "개인 일정", "회사·업무 일정", "체험단·블로그", "증시 요약"]
MARKET_TOKENS = ["KOSPI", "KOSDAQ", "S&P 500", "NASDAQ", "원/달러",
                 "원하시는 지표·구성 알려주시면 매일 아침 브리핑 때 같이 업데이트해 드릴게요"]


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve():
    handler = functools.partial(Quiet, directory=str(ROOT))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def main() -> int:
    from playwright.sync_api import sync_playwright

    OUT.mkdir(parents=True, exist_ok=True)
    httpd = serve()
    problems = []
    with sync_playwright() as p:
        b = p.chromium.launch()

        def open_page(block_data=False, storage=None, width=390, height=844):
            ctx = b.new_context(viewport={"width": width, "height": height}, device_scale_factor=2)
            pg = ctx.new_page()
            pg.on("console", lambda m: problems.append("console " + m.type + ": " + m.text)
                  if m.type == "error" and "Failed to load resource" not in m.text else None)
            pg.on("pageerror", lambda e: problems.append("pageerror: " + str(e)))
            if block_data:
                pg.route("**/data.json*", lambda r: r.abort())
            if storage is not None:
                pg.add_init_script("localStorage.setItem('pickleOffice.v1', %s)" % json.dumps(json.dumps(storage)))
            pg.goto(f"http://127.0.0.1:{PORT}/index.html", wait_until="networkidle")
            pg.wait_for_timeout(700)
            return pg

        def pins(pg):
            return pg.eval_on_selector_all(
                "#roomPins .pin",
                "els => els.map(e => ({label: e.getAttribute('aria-label'),"
                " right: +e.getBoundingClientRect().right.toFixed(1),"
                " bottom: +e.getBoundingClientRect().bottom.toFixed(1),"
                " dot: (b => ({x: b.left, y: b.top, r: b.right, b: b.bottom}))"
                "(e.querySelector('.pin-dot').getBoundingClientRect())}))",
            )

        def dismiss(pg):
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(220)

        def open_pin(pg, label, shot=None):
            dismiss(pg)
            pg.click(f'#roomPins .pin[aria-label="{label}"]')
            pg.wait_for_timeout(430)
            if shot:
                pg.screenshot(path=str(shot))
            return pg.text_content("#sheetTitle"), (pg.text_content("#sheetBody") or "").strip(), pg.text_content("#sheetFoot")

        def check_chrome(pg, where):
            title = pg.title()
            h1 = (pg.text_content(".brand h1") or "").strip()
            if title != "노영상 비서실":
                problems.append("%s: 페이지 타이틀이 %r (기대 '노영상 비서실')" % (where, title))
            if h1 != "노영상 비서실":
                problems.append("%s: 헤더 타이틀이 %r (기대 '노영상 비서실')" % (where, h1))
            mark = pg.eval_on_selector(
                ".brand-mark img",
                "e => ({src: e.getAttribute('src') || '', fit: getComputedStyle(e).objectFit,"
                " nat: e.naturalWidth, done: e.complete})",
            )
            if "icon-face" not in mark["src"] and "icon-192" not in mark["src"]:
                problems.append("%s: 좌측 상단 아이콘이 원숭이 프로필 이미지가 아님 (%r)" % (where, mark["src"]))
            if mark["fit"] != "cover":
                problems.append("%s: 아이콘 object-fit 이 %r (기대 cover)" % (where, mark["fit"]))
            if not mark["done"] or not mark["nat"]:
                problems.append("%s: 좌측 상단 아이콘 이미지를 읽지 못함" % where)
            man = pg.evaluate("async () => await (await fetch('./manifest.json')).json()")
            if man.get("name") != "노영상 비서실":
                problems.append("%s: manifest name 이 %r" % (where, man.get("name")))
            if man.get("short_name") != "비서실":
                problems.append("%s: manifest short_name 이 %r" % (where, man.get("short_name")))
            tabs = pg.evaluate(
                """() => [...document.querySelectorAll('.tab .t-label')].map(e => {
                     const r = e.getBoundingClientRect();
                     const cs = getComputedStyle(e);
                     return {text: e.textContent.trim(), w: +r.width.toFixed(1), h: +r.height.toFixed(1),
                             lh: parseFloat(cs.lineHeight) || parseFloat(cs.fontSize) * 1.2,
                             overflow: e.scrollWidth - e.clientWidth, tabW: +e.parentElement.getBoundingClientRect().width.toFixed(1)};
                   })"""
            )
            if [t["text"] for t in tabs] != ["비서실", "To-do list", "한투", "블로그", "헬스"]:
                problems.append("%s: 하단 탭 라벨이 %s" % (where, [t["text"] for t in tabs]))
            for t in tabs:
                if t["h"] > t["lh"] * 1.35:
                    problems.append("%s: '%s' 탭 라벨이 %d줄로 줄바꿈됨 (h=%.1f lh=%.1f)" % (where, t["text"], round(t["h"] / t["lh"]), t["h"], t["lh"]))
                if t["w"] > t["tabW"] - 4:
                    problems.append("%s: '%s' 탭 라벨이 탭 폭을 넘침 (%.1f > %.1f)" % (where, t["text"], t["w"], t["tabW"] - 4))
                if t["overflow"] > 0:
                    problems.append("%s: '%s' 탭 라벨이 잘림 (overflow %d)" % (where, t["text"], t["overflow"]))
            print("[%s] title/h1=%r tabs=%s" % (where, h1, [t["text"] for t in tabs]))

        # ---------- 1) 서버(data.json) 모드 ----------
        pg = open_page()
        check_chrome(pg, "server")
        got = pins(pg)
        print("[server] pins:", json.dumps([{k: v for k, v in g.items() if k != "dot"} for g in got], ensure_ascii=False))
        if [g["label"] for g in got] != PIN_LABELS:
            problems.append("핀 라벨이 예상과 다름: %s" % [g["label"] for g in got])
        room_w = pg.eval_on_selector(".room", "e => e.getBoundingClientRect().width")
        for g in got:
            if g["right"] > room_w + 1:
                problems.append("핀 '%s' 라벨이 방 밖으로 넘침 (%.1f > %.1f)" % (g["label"], g["right"], room_w))
        # 핀 동그라미끼리 겹치지 않는지
        dots = [(g["label"], g["dot"]) for g in got]
        for i in range(len(dots)):
            for j in range(i + 1, len(dots)):
                a, bb = dots[i][1], dots[j][1]
                if a["x"] < bb["r"] and bb["x"] < a["r"] and a["y"] < bb["b"] and bb["y"] < a["b"]:
                    problems.append("핀 '%s' 와 '%s' 동그라미가 겹침" % (dots[i][0], dots[j][0]))
        # 증시 요약 핀이 방 안(오른쪽 벽)에 있는지
        mk = [g for g in got if g["label"] == "증시 요약"][0]["dot"]
        if not (room_w * 0.70 < (mk["x"] + mk["r"]) / 2 < room_w * 0.95):
            problems.append("증시 요약 핀이 오른쪽 벽 범위를 벗어남")

        # 집 화면(시트 닫힌 상태) 미리보기
        pg.screenshot(path=str(OUT / "2026-11-30_노영상비서실_홈_수정.png"))

        for label, fname, target in (
            ("개인 일정", "2026-11-30_노영상비서실_핀_개인일정.png", "view-chae"),
            ("회사·업무 일정", "2026-11-30_노영상비서실_핀_회사업무.png", "view-hantu"),
            ("증시 요약", "2026-11-30_노영상비서실_핀_증시.png", "view-home"),
        ):
            title, body, foot = open_pin(pg, label, OUT / fname)
            print(f"[sheet] {label} → title={title!r} foot={foot!r}")
            print("        ", body.replace("\n", " | ")[:300])
            pg.click("#pinGo")
            pg.wait_for_timeout(350)
            active = pg.evaluate("document.querySelector('.view.is-active').id")
            print(f"        pinGo → {active}")
            if active != target:
                problems.append("%s 핀 이동 버튼이 %s 대신 %s" % (label, target, active))
            pg.click('.tab[data-go="home"]')
            pg.wait_for_timeout(300)
            dismiss(pg)

        # 증시 요약 시트 내용
        title, body, _ = open_pin(pg, "증시 요약")
        if title.strip() != "증시 요약":
            problems.append("증시 요약 시트 제목이 %r" % title)
        for token in MARKET_TOKENS:
            if token not in body:
                problems.append("증시 요약 시트에 '%s' 없음" % token)
        cards = pg.eval_on_selector_all("#sheetBody .mkt-card", "e => e.length")
        if cards != 5:
            problems.append("증시 요약 카드가 %d개 (기대 5개)" % cards)
        dismiss(pg)

        # ---------- 1-b) 320px: 탭 라벨 한 줄 ----------
        pg0 = open_page(width=320, height=568)
        check_chrome(pg0, "320")
        pg0.screenshot(path=str(OUT / "2026-11-30_노영상비서실_홈_320.png"))
        pg0.context.close()

        # ---------- 2) 사용 기록이 쌓인 경우 ----------
        storage = {
            "meetings": [
                {"id": "u1", "company": "삼성자산운용", "manager": "이도현", "title": "과장",
                 "when": "2026-12-03T09:30", "place": "서초 사옥", "story": "ETF 라인업", "status": "예정"},
                {"id": "u2", "company": "한국투자자산운용", "manager": "김서연", "title": "차장",
                 "when": "2026-12-22T10:30", "place": "여의도", "story": "", "status": "완료"},
            ],
            "tasks": [{"id": "t1", "category": "서류", "title": "등본 제출", "due": "2026-12-15", "memo": "", "done": False}],
            "blog": [], "health": [], "chae": {}, "seeded": True,
        }
        pg2 = open_page(storage=storage)
        title, body, foot = open_pin(pg2, "회사·업무 일정")
        body_flat = body.replace("\n", " ")
        print("[user-data sheet]", body_flat[:260])
        checks = [
            ("1건 예정", "사용자 기록 약속 1건 예정 반영"),
            ("삼성자산운용", "가장 빠른 약속 반영"),
            ("미완료 1건", "할 일 1건 반영"),
            ("샘플 포함", "샘플이 없으면 '(샘플 포함)' 표시가 없어야 함(반대 검사)"),
        ]
        for token, why in checks[:3]:
            if token not in body_flat:
                problems.append("사용자 기록 시트에 '%s' 없음 (%s)" % (token, why))
        if "샘플 포함" in body_flat:
            problems.append("사용자 기록만 있을 때 '샘플 포함' 이 붙음")
        pg2.context.close()

        # ---------- 3) 내장 fallback 모드 ----------
        pg3 = open_page(block_data=True)
        check_chrome(pg3, "fallback")
        got3 = pins(pg3)
        print("[fallback] pins:", [g["label"] for g in got3])
        if [g["label"] for g in got3] != PIN_LABELS:
            problems.append("fallback 핀 라벨이 예상과 다름: %s" % [g["label"] for g in got3])
        title3, body3, _ = open_pin(pg3, "회사·업무 일정")
        if "한국투자증권 기관영업부 입사" not in body3:
            problems.append("fallback 회사 시트에 입사 항목 없음")
        title4, body4, _ = open_pin(pg3, "개인 일정")
        if "알러지 검사" not in body4:
            problems.append("fallback 개인 시트에 알러지 검사 없음")
        print("[fallback] 개인 시트 머리:", body4.replace("\n", " ")[:120])
        title5, body5, _ = open_pin(pg3, "증시 요약")
        for token in MARKET_TOKENS:
            if token not in body5:
                problems.append("fallback 증시 요약 시트에 '%s' 없음" % token)
        pg3.context.close()

        b.close()
    httpd.shutdown()

    if problems:
        print("\n문제:", *problems, sep="\n- ")
        return 1
    print("\n모든 검증 통과")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
