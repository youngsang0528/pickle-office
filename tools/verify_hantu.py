#!/usr/bin/env python3
"""한투 탭 확장 검증: 루틴 체크리스트 + 행사 템플릿 5종 + 저장/복원 + 핀 시트.

    python3 tools/verify_hantu.py [출력폴더]

- 로컬 http 서버 + headless Chromium 390x844.
- 콘솔 에러/페이지 에러가 있으면 종료코드 1.
"""
import functools
import http.server
import json
import pathlib
import socketserver
import sys
import threading

PORT = 8934
ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "/workspace/downloads")
SHOT = OUT / "2026-11-30_피클비서실_한투템플릿.png"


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
    notes = []

    with sync_playwright() as p:
        b = p.chromium.launch()

        def open_page(block_data=False):
            ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2)
            pg = ctx.new_page()
            pg.on("console", lambda m: problems.append("console " + m.type + ": " + m.text)
                  if m.type == "error" and "Failed to load resource" not in m.text else None)
            pg.on("pageerror", lambda e: problems.append("pageerror: " + str(e)))
            if block_data:
                pg.route("**/data.json*", lambda r: r.abort())
            pg.goto(f"http://127.0.0.1:{PORT}/index.html", wait_until="networkidle")
            pg.wait_for_timeout(500)
            return pg

        pg = open_page()
        # ---- 하단 탭: 'To-do list' 라벨이 한 줄로 보이는지 ----
        tab = pg.eval_on_selector(
            '.tab[data-go="chae"] .t-label',
            "e => ({text: e.textContent.trim(), w: +e.getBoundingClientRect().width.toFixed(1),"
            " h: +e.getBoundingClientRect().height.toFixed(1),"
            " lh: parseFloat(getComputedStyle(e).lineHeight) || 12,"
            " tabW: +e.parentElement.getBoundingClientRect().width.toFixed(1)})",
        )
        print("[tab]", tab)
        if tab["text"] != "To-do list":
            problems.append("To-do list 탭 라벨이 %r" % tab["text"])
        if tab["h"] > tab["lh"] * 1.35:
            problems.append("To-do list 탭 라벨이 줄바꿈됨 (h=%.1f lh=%.1f)" % (tab["h"], tab["lh"]))
        if tab["w"] > tab["tabW"] - 4:
            problems.append("To-do list 탭 라벨이 탭 폭을 넘침 (%.1f > %.1f)" % (tab["w"], tab["tabW"] - 4))

        # ---- 한투 탭으로 ----
        pg.click('.tab[data-go="hantu"]')
        pg.wait_for_timeout(350)
        segs = pg.eval_on_selector_all("#hantuSeg button", "els => els.map(e => e.dataset.seg)")
        print("[seg]", segs)
        if segs != ["routine", "events", "meetings", "tasks"]:
            problems.append("서브탭이 4개가 아님: %s" % segs)

        # ---- 1) 루틴 ----
        n_items = pg.eval_on_selector_all("#hantuBody .ritem", "e => e.length")
        print("[routine] items:", n_items)
        if n_items < 20:
            problems.append("루틴 기본 항목이 부족함: %d" % n_items)
        first = pg.text_content("#hantuRoutineBar .n")
        print("[routine] progress:", first.strip())

        pg.locator("#hantuBody .ritem").nth(0).locator(".check").click()
        pg.wait_for_timeout(200)
        pg.locator("#hantuBody .ritem").nth(0).locator(".check").click()
        pg.wait_for_timeout(200)
        pg.locator("#hantuBody .ritem").nth(1).locator("[data-act='r-toggle']").click()
        pg.wait_for_timeout(250)
        prog = pg.text_content("#hantuRoutineBar .n").strip()
        print("[routine] after 1 check:", prog)
        if "1 /" not in prog:
            problems.append("체크 후 진행률이 반영되지 않음: %s" % prog)

        # 항목 추가 (시트 폼)
        pg.click("#hantuRoutineBar [data-act='r-add']")
        pg.wait_for_timeout(350)
        pg.fill("#f_title", "사내 메신저 확인")
        pg.fill("#f_hint", "밤사이 온 공지")
        pg.click("#sheetSave")
        pg.wait_for_timeout(300)
        added = pg.eval_on_selector_all("#hantuBody .ritem .rt", "els => els.map(e => e.textContent)")
        if "사내 메신저 확인" not in added:
            problems.append("루틴 항목 추가가 안 됨")
        else:
            notes.append("루틴 항목 추가 OK")

        # ---- 2) 행사 템플릿 5종 ----
        pg.click('#hantuSeg [data-seg="events"]')
        pg.wait_for_timeout(300)
        pg.click("#hantuEventBar [data-act='ev-new']")
        pg.wait_for_timeout(350)
        types = pg.eval_on_selector_all("#sheetBody .tpl b", "els => els.map(e => e.textContent)")
        print("[types]", types)
        if len(types) != 5:
            problems.append("행사 템플릿이 5종이 아님: %s" % types)

        # 첫 번째(국내 NDR)로 만들기
        pg.locator("#sheetBody .tpl").nth(0).click()
        pg.wait_for_timeout(400)
        pg.fill("#f_title", "[기업명] 국내 NDR")
        pg.fill("#f_analyst", "[애널리스트]")
        pg.click("#sheetSave")
        pg.wait_for_timeout(500)
        title = pg.text_content("#sheetTitle").strip()
        n_checks = pg.eval_on_selector_all("#sheetBody .evchk", "e => e.length")
        print("[event] sheet:", title, "checks:", n_checks)
        if n_checks < 9:
            problems.append("NDR 체크리스트가 부족함: %d" % n_checks)

        # 체크 토글
        pg.locator("#sheetBody .evchk").nth(0).locator(".check").click()
        pg.wait_for_timeout(250)
        cdone = pg.eval_on_selector_all("#sheetBody .evchk.done", "e => e.length")
        if cdone != 1:
            problems.append("행사 체크 토글이 안 됨")

        # 타임테이블 슬롯 추가
        pg.click("#sheetBody [data-eact='row-add'][data-list='slots']")
        pg.wait_for_timeout(350)
        pg.fill("#f_time", "8/4 09:10")
        pg.select_option("#f_mode", "대면")
        pg.fill("#f_org", "[기관명]")
        pg.fill("#f_manager", "[담당자]")
        pg.fill("#f_contact", "010-0000-0000")
        pg.click("#sheetSave")
        pg.wait_for_timeout(500)
        rows = pg.eval_on_selector_all("#sheetBody .lrow .lm", "els => els.map(e => e.textContent)")
        print("[event] rows:", rows)
        if not rows:
            problems.append("타임테이블 행 추가가 안 됨")

        # 점심·차량 섹션 존재 확인
        secs = pg.eval_on_selector_all("#sheetBody .evs-sec h4", "els => els.map(e => e.textContent.trim())")
        print("[sections]", secs)
        for need in ("타임테이블", "점심 식사", "차량 픽업"):
            if not any(s.startswith(need) for s in secs):
                problems.append("행사 시트에 '%s' 섹션이 없음" % need)

        # 메모 저장
        pg.fill("#sheetBody textarea.ev-note", "초청장 발송 완료, 차량은 법인차 확인")
        pg.wait_for_timeout(200)

        # 상태 변경
        pg.click("#evFState")
        pg.wait_for_timeout(300)
        st = pg.text_content("#sheetBody .status").strip()
        print("[event] status:", st)
        if st != "진행":
            problems.append("상태 변경이 안 됨: %s" % st)

        pg.keyboard.press("Escape")
        pg.wait_for_timeout(300)
        card = pg.text_content("#hantuBody .entry.ev")
        print("[card]", " ".join(card.split())[:160])
        for need in ("국내 NDR", "체크 1/9", "타임테이블 1"):
            if need not in " ".join(card.split()):
                problems.append("행사 카드에 '%s'가 없음" % need)

        # 나머지 4종도 만들기
        for idx, label in [(2, "스파콜"), (3, "Preview 세미나"), (4, "전문가 세미나"), (5, "Corp Day")]:
            pg.click("#hantuEventBar [data-act='ev-new']")
            pg.wait_for_timeout(320)
            pg.locator("#sheetBody .tpl").nth(idx-1).click()
            pg.wait_for_timeout(380)
            pg.fill("#f_title", "[예시] " + label)
            pg.click("#sheetSave")
            pg.wait_for_timeout(450)
            if pg.is_visible("#sheet"):
                sc = pg.eval_on_selector_all("#sheetBody .evchk", "e => e.length")
                if sc < 5:
                    problems.append("%s 체크리스트 부족: %d" % (label, sc))
                pg.keyboard.press("Escape")
                pg.wait_for_timeout(250)
            else:
                problems.append("%s 만들기 실패" % label)
        cnt = pg.eval_on_selector_all("#hantuBody .entry.ev", "e => e.length")
        print("[events] cards:", cnt)
        if cnt != 5:
            problems.append("행사 카드가 5개가 아님: %d" % cnt)

        # 필터
        pg.click("#hantuEventBar [data-ef='corpday']")
        pg.wait_for_timeout(250)
        fcnt = pg.eval_on_selector_all("#hantuBody .entry.ev", "e => e.length")
        if fcnt != 1:
            problems.append("유형 필터가 안 됨: %d" % fcnt)
        pg.click("#hantuEventBar [data-ef='all']")
        pg.wait_for_timeout(220)

        # ---- 3) 홈 핀 시트 연계 ----
        pg.click('.tab[data-go="home"]')
        pg.wait_for_timeout(300)
        pg.click('#roomPins .pin[aria-label="회사·업무 일정"]')
        pg.wait_for_timeout(450)
        sheet = pg.text_content("#sheetBody")
        for need in ("오늘 루틴", "행사 · 미팅", "운용사 약속", "업무 · 할 일"):
            if need not in sheet:
                problems.append("핀 시트에 '%s' 없음" % need)
        print("[pin]", " / ".join(sheet.split())[:200])
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(250)

        # ---- 4) 스크린샷 (한투 · 행사 탭) ----
        pg.click('.tab[data-go="hantu"]')
        pg.wait_for_timeout(300)
        pg.click('#hantuSeg [data-seg="routine"]')
        pg.wait_for_timeout(400)
        pg.screenshot(path=str(SHOT), full_page=False)
        print("[shot]", SHOT)

        # ---- 5) 새로고침 후 영구 저장 확인 ----
        pg.reload(wait_until="networkidle")
        pg.wait_for_timeout(600)
        pg.click('.tab[data-go="hantu"]')
        pg.wait_for_timeout(350)
        prog2 = pg.text_content("#hantuRoutineBar .n").strip()
        pg.click('#hantuSeg [data-seg="events"]')
        pg.wait_for_timeout(350)
        cnt2 = pg.eval_on_selector_all("#hantuBody .entry.ev", "e => e.length")
        print("[persist]", prog2, "events:", cnt2)
        if cnt2 != 5:
            problems.append("새로고침 후 행사가 유지되지 않음: %d" % cnt2)
        if "1 /" not in prog2:
            problems.append("새로고침 후 루틴 체크가 유지되지 않음: %s" % prog2)
        # 메모 유지
        pg.click("#hantuBody .entry.ev:last-child")
        pg.wait_for_timeout(400)
        memo = pg.eval_on_selector("#sheetBody textarea.ev-note", "e => e.value") if pg.is_visible("#sheetBody textarea.ev-note") else ""
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(200)

        # ---- 6) fallback(data.json 차단) 모드 ----
        pg2 = open_page(block_data=True)
        pg2.click('.tab[data-go="hantu"]')
        pg2.wait_for_timeout(400)
        fn = pg2.eval_on_selector_all("#hantuBody .ritem", "e => e.length")
        pg2.click('#hantuSeg [data-seg="events"]')
        pg2.wait_for_timeout(300)
        pg2.click("#hantuEventBar [data-act='ev-new']")
        pg2.wait_for_timeout(350)
        ft = pg2.eval_on_selector_all("#sheetBody .tpl", "e => e.length")
        print("[fallback] routine:", fn, "types:", ft)
        if fn < 20 or ft != 5:
            problems.append("fallback 모드에서 템플릿이 안 뜸 (routine %d, types %d)" % (fn, ft))

        b.close()
    httpd.shutdown()

    for n in notes:
        print("·", n)
    if problems:
        print("\n문제:")
        for x in problems:
            print(" -", x)
        return 1
    print("\n모든 검증 통과")
    return 0


if __name__ == "__main__":
    sys.exit(main())
