#!/usr/bin/env python3
"""핫스팟 4개 검증: 홈(390x844) + 핀 시트 + fallback/빈 데이터 시나리오.

    python3 pickle-office/tools/verify_pins.py [출력폴더]

- 로컬 http 서버를 띄워 data.json(서버 모드)으로 검증하고,
  data.json 요청을 막아 내장 fallback 모드도 함께 확인합니다.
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

        def open_page(block_data=False, storage=None):
            ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2)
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
                " bottom: +e.getBoundingClientRect().bottom.toFixed(1)}))",
            )

        def dismiss(pg):
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(220)

        def open_pin(pg, label):
            dismiss(pg)
            pg.click(f'#roomPins .pin[aria-label="{label}"]')
            pg.wait_for_timeout(420)
            return pg.text_content("#sheetTitle"), (pg.text_content("#sheetBody") or "").strip(), pg.text_content("#sheetFoot")

        # ---------- 1) 서버(data.json) 모드 ----------
        pg = open_page()
        got = pins(pg)
        print("[server] pins:", json.dumps(got, ensure_ascii=False))
        if len(got) != 4:
            problems.append("서버 모드 핀 개수가 %d개" % len(got))
        if [g["label"] for g in got] != ["오늘 브리핑", "개인·사생활 일정", "회사·업무 일정", "체험단·블로그"]:
            problems.append("핀 라벨이 예상과 다름: %s" % [g["label"] for g in got])
        room_w = pg.eval_on_selector(".room", "e => e.getBoundingClientRect().width")
        for g in got:
            if g["right"] > room_w + 1:
                problems.append("핀 '%s' 라벨이 방 밖으로 넘침 (%.1f > %.1f)" % (g["label"], g["right"], room_w))

        # 집 화면(시트 닫힌 상태) 미리보기
        pg.screenshot(path=str(OUT / "2026-11-30_피클비서실_홈_수정.png"))

        for label, fname in (("개인·사생활 일정", "2026-11-30_피클비서실_핀_개인일정.png"),
                             ("회사·업무 일정", "2026-11-30_피클비서실_핀_회사업무.png")):
            title, body, foot = open_pin(pg, label)
            print(f"[sheet] {label} → title={title!r} foot={foot!r}")
            print("        ", body.replace("\n", " | ")[:300])
            pg.screenshot(path=str(OUT / fname))
            # 이동 버튼 동작
            target = "view-chae" if label == "개인·사생활 일정" else "view-hantu"
            pg.click("#pinGo")
            pg.wait_for_timeout(350)
            active = pg.evaluate("document.querySelector('.view.is-active').id")
            print(f"        pinGo → {active}")
            if active != target:
                problems.append("%s 핀 이동 버튼이 %s 대신 %s" % (label, target, active))
            pg.click('.tab[data-go="home"]')
            pg.wait_for_timeout(300)
            dismiss(pg)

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
        got3 = pins(pg3)
        print("[fallback] pins:", [g["label"] for g in got3])
        if [g["label"] for g in got3] != ["오늘 브리핑", "개인·사생활 일정", "회사·업무 일정", "체험단·블로그"]:
            problems.append("fallback 핀 라벨이 예상과 다름: %s" % [g["label"] for g in got3])
        title3, body3, _ = open_pin(pg3, "회사·업무 일정")
        if "한국투자증권 기관영업부 입사" not in body3:
            problems.append("fallback 회사 시트에 입사 항목 없음")
        title4, body4, _ = open_pin(pg3, "개인·사생활 일정")
        if "알러지 검사" not in body4:
            problems.append("fallback 개인 시트에 알러지 검사 없음")
        print("[fallback] 개인 시트 머리:", body4.replace("\n", " ")[:120])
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
