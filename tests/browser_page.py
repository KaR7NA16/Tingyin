import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from watermark.server import WatermarkServer

FAKE = PROJECT / "tests" / "fake_audiowmark.py"
SCREENSHOT_DIR = os.environ.get("WATERMARK_SCREENSHOT_DIR")


def main():
    home = Path(tempfile.mkdtemp())
    source = home / "in.wav"
    source.write_text("in", encoding="utf-8")
    os.environ["AUDIOWMARK_LOG"] = str(home / "calls.log")
    os.environ["AUDIOWMARK_GET_JSON"] = str(home / "get.json")
    os.environ.pop("AUDIOWMARK_FAIL", None)
    server = WatermarkServer(
        home,
        [sys.executable, str(FAKE)],
        browse=lambda kind, initial="": str(source),
    )
    server.start(0)
    try:
        walk(server, home)
    finally:
        server.stop()


def walk(server, home):
    errors = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.context.grant_permissions(
            ["clipboard-read", "clipboard-write"], origin=server.url
        )
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(server.url)
        wait_library(page)

        page.get_by_role("heading", name="听印").wait_for()
        page.get_by_role("heading", name="作品库").wait_for()
        page.get_by_text("水印对照记录").first.wait_for()
        if page.eval_on_selector("main", "el => getComputedStyle(el).width") != "680px":
            raise AssertionError("主栏宽度不再是 680px")
        check_home_contract(page)
        check_initial_contrast(page)
        check_empty_action(page)
        check_ai_settings(page)
        capture(page, "home-empty")

        page.route("**/api/records*", lambda route: route.abort())
        page.evaluate("() => loadRecords()")
        page.wait_for_selector("#records-retry", state="visible")
        if "网络请求失败" not in page.text_content("#query-notice"):
            raise AssertionError(page.text_content("#query-notice"))
        page.unroute("**/api/records*")
        page.click("#records-retry")
        wait_total(page, 0)

        create_keys(page)
        message = write_first_record(page, home)
        assert_readonly_identity(page)
        if not page.is_disabled("#save"):
            raise AssertionError("未修改时保存按钮应禁用")
        page.get_by_text("密钥可用").first.wait_for()
        capture(page, "record-detail")

        check_detection(page, home, message)
        check_library_row_contract(page)
        assert_contrast(
            page,
            "#library-search",
            "#library-search",
            pseudo="::placeholder",
            label="亮色搜索占位符",
        )
        open_first_row(page)
        save_metadata(page, home, message)
        check_dirty_guard(page)

        page.fill("#library-search", "甲改")
        wait_total(page, 1)
        open_first_row(page)
        page.click("#back-to-library")
        wait_library(page)
        if page.input_value("#library-search") != "甲改":
            raise AssertionError("返回作品库后搜索词丢失")

        page.fill("#library-search", message.upper())
        wait_total(page, 1)
        page.wait_for_function(
            """() => {
              const rows = document.querySelectorAll('#records .record-item.is-exact');
              return rows.length === 1 && document.querySelector('#records mark');
            }"""
        )
        if not page.is_hidden("#view-record"):
            raise AssertionError("精确搜索不应自动打开详情")
        if page.text_content("#records mark").strip() != message:
            raise AssertionError("精确搜索结果没有高亮消息")
        assert_contrast(page, "mark", "mark", label="搜索结果高亮")

        open_first_row(page)
        rebound = check_rebind_and_dirty_preservation(page, home, message)
        page.click("#back-to-library")
        wait_library(page)
        if page.input_value("#library-search") != rebound:
            raise AssertionError("重新绑定后精确搜索词没有同步")
        page.fill("#library-search", "")
        wait_library(page)

        check_ai_metadata_proposal(page, server, home, rebound)
        check_ai_rebind_proposal(page, server, home, rebound)
        check_conflict_reload(page, server, home, rebound)
        check_missing_key_entry(page, home, rebound)

        seed_records(server, home)
        page.evaluate("() => loadRecords()")
        page.wait_for_function(
            "() => document.querySelector('#records-total').textContent.includes('共 21 条')"
        )
        check_seeded_rows(page)
        if page.is_hidden("#pagination"):
            raise AssertionError("超过 20 条时应显示分页")
        capture(page, "library-page-1")
        page.click("#page-next")
        page.wait_for_function(
            "() => document.querySelector('#page-label').textContent.includes('第 21 条')"
        )
        open_first_row(page)
        page.click("#back-to-library")
        wait_library(page)
        if "第 21 条" not in page.text_content("#page-label"):
            raise AssertionError("从详情返回后分页没有保持")

        page.fill("#library-search", "批量 07")
        wait_total(page, 1)
        if not page.is_hidden("#pagination"):
            raise AssertionError("单条搜索结果不应显示分页")
        page.fill("#library-search", "")
        wait_total(page, 21)

        page.fill("#library-search", "不存在的作品")
        wait_total(page, 0)
        if page.is_hidden("#search-box"):
            raise AssertionError("搜索无结果时不应隐藏搜索框")
        if "没有匹配的作品" not in page.text_content("#records-empty"):
            raise AssertionError(page.text_content("#records-empty"))
        page.click("#empty-action")
        wait_total(page, 21)
        if page.input_value("#library-search") != "":
            raise AssertionError("清除搜索没有清空输入")

        page.fill("#library-search", "批量 01")
        wait_total(page, 1)
        if "2025-12-05" not in page.text_content("#records .record-meta"):
            raise AssertionError("跨年作品没有显示完整年份")
        page.fill("#library-search", "")
        wait_total(page, 21)

        page.set_viewport_size({"width": 375, "height": 800})
        page.wait_for_timeout(100)
        check_mobile_layout(page)
        overflow = page.evaluate(
            "() => document.documentElement.scrollWidth > window.innerWidth"
        )
        if overflow:
            raise AssertionError("窄屏出现横向溢出")
        capture(page, "home-mobile")
        check_dark_theme(page, rebound)

        catalog = json.loads((home / "catalog.json").read_text(encoding="utf-8"))
        if catalog["schema"] != 1:
            raise AssertionError("作品库没有写入 schema")
        if len(catalog["records"]) != 21:
            raise AssertionError(len(catalog["records"]))
        if errors:
            raise AssertionError("页面脚本错误：" + " | ".join(errors))
        browser.close()


def check_home_contract(page):
    if not page.is_hidden("#ai-body"):
        raise AssertionError("AI 任务区默认应收起")
    if page.get_attribute("#ai-toggle", "aria-expanded") != "false":
        raise AssertionError("AI 折叠按钮的初始状态不正确")
    if not page.is_hidden("#search-box"):
        raise AssertionError("空作品库不应显示搜索框")
    if not page.is_hidden("#pagination"):
        raise AssertionError("空作品库不应显示分页")
    if "还没有作品" not in page.text_content("#empty-text"):
        raise AssertionError(page.text_content("#empty-text"))
    if page.text_content("#empty-action").strip() != "写入第一件作品":
        raise AssertionError("空作品库缺少写入入口")
    positions = page.evaluate(
        """() => ({
          ai: document.querySelector('#ai-heading').getBoundingClientRect().top,
          library: document.querySelector('#library-heading').getBoundingClientRect().top,
        })"""
    )
    if positions["ai"] >= positions["library"]:
        raise AssertionError("AI 入口没有排在作品库之前")
    if positions["library"] >= 320:
        raise AssertionError("作品库没有进入首屏主要区域")


def check_initial_contrast(page):
    tokens = page.evaluate(
        """() => {
          const style = getComputedStyle(document.documentElement);
          return {
            muted: style.getPropertyValue('--text-muted').trim(),
            surface0: style.getPropertyValue('--surface-0').trim(),
            surface1: style.getPropertyValue('--surface-1').trim(),
            surface2: style.getPropertyValue('--surface-2').trim(),
            warning: style.getPropertyValue('--text-warning').trim(),
            warningBg: style.getPropertyValue('--bg-warning').trim(),
          };
        }"""
    )
    for background in ("surface0", "surface2"):
        ratio = contrast_ratio(tokens["muted"], tokens[background])
        if ratio < 4.5:
            raise AssertionError(
                f"亮色弱文本对 {background} 对比度不足：{ratio:.2f}"
            )
    for background in ("surface1", "warningBg"):
        ratio = contrast_ratio(tokens["warning"], tokens[background])
        if ratio < 4.5:
            raise AssertionError(
                f"亮色警示文本对 {background} 对比度不足：{ratio:.2f}"
            )


def check_empty_action(page):
    page.click("#empty-action")
    page.wait_for_selector("#view-write:not([hidden])")
    page.click("#back-home-write")
    wait_library(page)
    if not page.is_hidden("#ai-body"):
        raise AssertionError("从写入页返回后 AI 应保持收起")


def check_ai_settings(page):
    page.click("#ai-toggle")
    page.wait_for_selector("#ai-body:not([hidden])")
    page.click("#ai-settings")
    page.wait_for_selector("#ai-config:not([hidden])")
    page.fill("#ai-base", "https://api.example.test/v1")
    page.fill("#ai-model", "test-model")
    page.fill("#ai-key", "test-secret")
    if not page.is_disabled("#ai-run"):
        raise AssertionError("存在未保存的 AI 设置时不应允许执行")
    if page.is_disabled("#ai-save"):
        raise AssertionError("存在修改时保存设置按钮应可用")

    page.set_viewport_size({"width": 852, "height": 900})
    page.wait_for_timeout(50)
    check_ai_settings_layout(page, 852)
    page.set_viewport_size({"width": 1280, "height": 900})
    page.click("#ai-save")
    page.wait_for_function(
        "() => document.querySelector('#ai-settings-status').textContent.includes('已保存')"
    )
    if page.is_disabled("#ai-run"):
        raise AssertionError("保存 AI 设置后执行按钮仍被禁用")

    page.reload()
    wait_library(page)
    page.wait_for_function(
        "() => document.querySelector('#ai-base').value === 'https://api.example.test/v1'"
    )
    if not page.is_hidden("#ai-body"):
        raise AssertionError("刷新后 AI 任务区应恢复默认收起")
    page.click("#ai-toggle")
    page.click("#ai-settings")
    page.wait_for_selector("#ai-config:not([hidden])")
    if page.input_value("#ai-base") != "https://api.example.test/v1":
        raise AssertionError("刷新后接口地址没有保留")
    if page.input_value("#ai-model") != "test-model":
        raise AssertionError("刷新后模型没有保留")
    if page.input_value("#ai-key") != "test-secret":
        raise AssertionError("刷新后接口密钥没有保留")

    page.set_viewport_size({"width": 375, "height": 800})
    page.wait_for_timeout(50)
    check_ai_settings_layout(page, 375)
    capture(page, "settings-mobile")

    page.fill("#ai-base", "")
    page.fill("#ai-model", "")
    page.fill("#ai-key", "")
    page.click("#ai-save")
    page.wait_for_function(
        "() => document.querySelector('#ai-settings-status').textContent.includes('已保存')"
    )
    delay_fetch(page, "/api/ai", 250)
    try:
        page.click("#ai-run")
        page.wait_for_function(
            "() => document.querySelector('#ai-run').disabled"
            " && document.querySelector('#ai-run').textContent.includes('执行中')"
        )
        page.evaluate("() => runAi()")
        page.wait_for_function(
            "() => document.querySelector('#ai-reply').textContent.includes('未配置模型接口')"
        )
        if fetch_count(page, "/api/ai") != 1:
            raise AssertionError("重复执行 AI 时发出了多个请求")
    finally:
        restore_fetch(page)
    page.click("#ai-settings")
    page.click("#ai-toggle")
    page.set_viewport_size({"width": 1280, "height": 900})


def check_ai_settings_layout(page, width):
    if page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth"):
        raise AssertionError(f"{width}px 下 AI 设置出现横向溢出")
    if page.eval_on_selector("#ai-settings", "el => getComputedStyle(el).whiteSpace") != "nowrap":
        raise AssertionError(f"{width}px 下 AI 设置按钮会拆行")
    geometry = page.evaluate(
        """() => {
          const field = document.querySelector('#ai-base').getBoundingClientRect();
          const panel = document.querySelector('#ai-config').getBoundingClientRect();
          return { fieldWidth: field.width, fieldRight: field.right, panelRight: panel.right };
        }"""
    )
    if geometry["fieldWidth"] < 180:
        raise AssertionError(f"{width}px 下接口地址输入区过窄")
    if geometry["fieldRight"] > geometry["panelRight"] + 1:
        raise AssertionError(f"{width}px 下接口地址溢出设置面板")


def check_library_row_contract(page):
    row = page.locator("#records .record-item").first
    if row.locator(".status-pill").count() != 1:
        raise AssertionError("列表应只显示一个汇总状态")
    if row.locator(".record-badges").count():
        raise AssertionError("列表仍显示旧的多个状态胶囊")
    if not row.locator(".record-byline").count():
        raise AssertionError("列表缺少艺术家/用户次行")
    clamp = page.eval_on_selector(
        "#records .record-name", "el => getComputedStyle(el).webkitLineClamp"
    )
    if str(clamp) != "2":
        raise AssertionError(f"曲名没有限制为两行：{clamp}")


def check_seeded_rows(page):
    check_library_row_contract(page)
    first = page.locator("#records .record-item").first
    if "水印缺失" not in first.locator(".status-pill").text_content():
        raise AssertionError(first.locator(".status-pill").text_content())
    if "缺少" in first.locator(".status-pill").text_content():
        raise AssertionError("单项缺失不应显示多项汇总")


def check_missing_key_entry(page, home, message):
    key_path = home / "keys" / "other.key"
    if not key_path.exists():
        raise AssertionError("测试前置密钥不存在")
    key_path.unlink()
    page.evaluate("(message) => openRecord(message)", message)
    wait_detail(page)
    if page.is_hidden("#missing-key-action"):
        raise AssertionError("密钥缺失时没有生成入口")
    page.click("#detect-work")
    page.wait_for_function(
        "() => document.querySelector('#record-notice').textContent.includes('密钥文件缺失')"
    )
    if not page.is_hidden("#view-detect"):
        raise AssertionError("密钥缺失时不应进入检出页")
    page.click("#create-missing-key")
    page.wait_for_selector("#view-write:not([hidden])")
    if page.input_value("#new-key") != "other":
        raise AssertionError("生成入口没有带入缺失的密钥标识")
    page.click("#generate-key")
    wait_for_file(key_path)
    page.wait_for_function(
        "() => [...document.querySelector('#write-key').options].some(o => o.value === 'other')"
    )
    if not key_path.exists():
        raise AssertionError("缺失密钥没有被重新生成")
    page.click("#back-home-write")
    wait_library(page)


def wait_for_file(path, timeout=3):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.is_file():
            return
        time.sleep(0.05)
    raise AssertionError(f"等待文件失败：{path}")


def check_mobile_layout(page):
    if not page.is_hidden("#ai-body"):
        page.click("#ai-toggle")
    for selector in ("#open-write", "#open-detect", "#records .record-open"):
        box = page.locator(selector).first.bounding_box()
        if not box or box["height"] < 44:
            raise AssertionError(f"375px 下 {selector} 触控目标过小")
    if page.eval_on_selector("#records .record-item", "el => getComputedStyle(el).flexDirection") != "row":
        raise AssertionError("移动端列表不应改成纵向卡片")
    open_first_row(page)
    for selector in ("#back-to-library", "#copy-message", "#open-rebind"):
        box = page.locator(selector).bounding_box()
        if not box or box["height"] < 44:
            raise AssertionError(f"375px 下 {selector} 触控目标过小")
    if page.eval_on_selector("#open-rebind", "el => getComputedStyle(el).whiteSpace") != "nowrap":
        raise AssertionError("375px 下重新绑定按钮会拆字")
    identity = page.evaluate(
        """() => {
          const code = document.querySelector('#detail-message');
          return {
            codeOverflow: code.scrollWidth > code.clientWidth + 1,
            wide: document.documentElement.scrollWidth > window.innerWidth,
          };
        }"""
    )
    if identity["codeOverflow"] or identity["wide"]:
        raise AssertionError("375px 下消息或页面出现横向溢出")
    capture(page, "detail-mobile")
    page.click("#open-rebind")
    page.wait_for_selector("#rebind-dialog[open]")
    direction = page.eval_on_selector(
        "#rebind-dialog .dialog-actions", "el => getComputedStyle(el).flexDirection"
    )
    if direction == "column-reverse":
        raise AssertionError("移动端对话框仍反转了视觉顺序")
    for selector in ("#rebind-cancel", "#rebind-confirm"):
        box = page.locator(selector).bounding_box()
        if not box or box["height"] < 44:
            raise AssertionError(f"375px 下 {selector} 触控目标过小")
    capture(page, "rebind-dialog-mobile")
    page.click("#rebind-cancel")
    page.wait_for_selector("#rebind-dialog", state="hidden")
    page.click("#back-to-library")
    wait_library(page)


def check_dark_theme(page, message):
    page.set_viewport_size({"width": 1280, "height": 900})
    page.emulate_media(color_scheme="dark")
    page.wait_for_timeout(100)
    tokens = page.evaluate(
        """() => {
          const style = getComputedStyle(document.documentElement);
          return {
            muted: style.getPropertyValue('--text-muted').trim(),
            surface0: style.getPropertyValue('--surface-0').trim(),
            surface2: style.getPropertyValue('--surface-2').trim(),
            warning: style.getPropertyValue('--text-warning').trim(),
            warningBg: style.getPropertyValue('--bg-warning').trim(),
          };
        }"""
    )
    for background in ("surface0", "surface2"):
        ratio = contrast_ratio(tokens["muted"], tokens[background])
        if ratio < 4.5:
            raise AssertionError(
                f"暗色弱文本对 {background} 对比度不足：{ratio:.2f}"
            )
    for background in ("surface2", "warningBg"):
        ratio = contrast_ratio(tokens["warning"], tokens[background])
        if ratio < 4.5:
            raise AssertionError(
                f"暗色警示文本对 {background} 对比度不足：{ratio:.2f}"
            )
    assert_contrast(
        page,
        "#library-search",
        "#library-search",
        pseudo="::placeholder",
        label="暗色搜索占位符",
    )

    page.fill("#library-search", message)
    wait_total(page, 1)
    assert_contrast(page, "mark", "mark", label="暗色搜索结果高亮")
    open_first_row(page)
    assert_contrast(page, ".warning", ".identity-panel", label="暗色警示")
    capture(page, "detail-dark")
    page.click("#back-to-library")
    wait_library(page)
    page.fill("#library-search", "")
    wait_total(page, 21)
    capture(page, "home-dark")
    page.set_viewport_size({"width": 375, "height": 800})
    page.wait_for_timeout(100)
    capture(page, "home-dark-mobile")


def create_keys(page):
    page.click("#open-write")
    for key_id in ("studio", "other"):
        page.fill("#new-key", key_id)
        page.click("#generate-key")
        page.wait_for_function(
            "(keyId) => [...document.querySelector('#write-key').options].some(o => o.value === keyId)",
            arg=key_id,
        )


def write_first_record(page, home):
    page.click("#browse-source")
    page.wait_for_function("() => document.querySelector('#write-source').value.length > 0")
    page.fill("#write-output", str(home / "out.wav"))
    page.fill("#write-artist", "甲")
    page.fill("#write-title", "曲")
    page.fill("#write-user", "用户")
    page.select_option("#write-key", "studio")
    delay_fetch(page, "/api/embed", 250)
    try:
        page.click("#embed")
        page.wait_for_function(
            "() => document.querySelector('#embed').disabled"
            " && document.querySelector('#embed').textContent.includes('写入中')"
        )
        page.evaluate("() => document.getElementById('embed').click()")
        wait_detail(page)
        if fetch_count(page, "/api/embed") != 1:
            raise AssertionError("重复点击写入按钮时发出了多个请求")
    finally:
        restore_fetch(page)
    message = page.text_content("#detail-message").strip()
    if len(message) != 32:
        raise AssertionError(message)
    page.click("#copy-message")
    page.wait_for_function(
        "() => document.querySelector('#save-status').textContent.includes('已复制')"
    )
    if page.evaluate("() => navigator.clipboard.readText()") != message:
        raise AssertionError("复制按钮没有写入完整消息")
    assert_contrast(page, ".warning", ".identity-panel", label="亮色警示")
    return message


def assert_readonly_identity(page):
    for selector in ("#detail-message", "#detail-key"):
        if page.evaluate("(selector) => document.querySelector(selector).tagName", selector) != "CODE":
            raise AssertionError(f"{selector} 不再展示为只读代码")
    if page.locator("#edit-message").count() or page.locator("#edit-key").count():
        raise AssertionError("详情表单仍暴露可编辑的身份字段")


def check_detection(page, home, message):
    (home / "get.json").write_text(
        json.dumps({
            "matches": [
                {"bits": message, "type": "A", "quality": 1.4, "error": 0.2},
                {"bits": message, "type": "B", "quality": 1.3, "error": 0.3},
                {"bits": message, "type": "ALL", "quality": 1.5, "error": 0.1},
                {"bits": "ff" * 16, "type": "CLIP-A", "quality": 0.2, "error": 0.8},
                {"bits": "ee" * 16, "type": "CLIP-B", "quality": 0.1, "error": 0.9},
            ]
        }),
        encoding="utf-8",
    )
    delay_fetch(page, "/api/detect", 250)
    try:
        page.click("#detect-work")
        page.wait_for_selector("#view-detect:not([hidden])")
        page.wait_for_function(
            "() => document.querySelector('#detect-run').disabled"
            " && document.querySelector('#detect-run').textContent.includes('检出中')"
        )
        page.evaluate("() => detect()")
        page.wait_for_selector("#detect-card .hit")
        page.wait_for_selector("#detect-card .miss")
        groups = page.eval_on_selector_all(
            "#detect-card .detect-group", "elements => elements.length"
        )
        hit_patterns = page.eval_on_selector_all(
            "#detect-card .detect-group.is-hit .detect-pattern",
            "elements => elements.length",
        )
        miss_patterns = page.eval_on_selector_all(
            "#detect-card .detect-group.is-miss .detect-pattern",
            "elements => elements.length",
        )
        if groups != 2 or hit_patterns != 3 or miss_patterns != 2:
            raise AssertionError((groups, hit_patterns, miss_patterns))
        if "查看 3 条原始结果" not in page.text_content(
            "#detect-card .detect-group.is-hit summary"
        ):
            raise AssertionError("同一消息的结果没有合并为一份明细")
        page.click("#detect-card .detect-group.is-hit summary")
        page.wait_for_selector(
            "#detect-card .detect-group.is-hit .detect-pattern", state="visible"
        )
        if fetch_count(page, "/api/detect") != 1:
            raise AssertionError("重复点击检出按钮时发出了多个请求")
    finally:
        restore_fetch(page)
    page.click("#back-home-detect")
    wait_library(page)


def save_metadata(page, home, message):
    page.fill("#edit-artist", "甲改")
    if page.is_disabled("#save"):
        raise AssertionError("编辑元数据后保存按钮仍禁用")
    page.click("#save")
    page.wait_for_function(
        "() => document.querySelector('#save-status').textContent.startsWith('已保存 ')",
        timeout=5000,
    )
    catalog = json.loads((home / "catalog.json").read_text(encoding="utf-8"))
    record = catalog["records"][message]
    if record["artist"] != "甲改" or record["version"] != 2:
        raise AssertionError(record)
    if page.text_content("#detail-message").strip() != message:
        raise AssertionError("普通保存改动了消息")


def check_dirty_guard(page):
    page.fill("#edit-artist", "临时")
    page.click("#back-to-library")
    page.wait_for_selector("#confirm-dialog[open]")
    page.click("#confirm-cancel")
    page.wait_for_selector("#confirm-dialog", state="hidden")
    if page.is_hidden("#view-record"):
        raise AssertionError("取消放弃修改时不应离开详情")
    if page.input_value("#edit-artist") != "临时":
        raise AssertionError("取消放弃修改时输入被清空")
    page.click("#back-to-library")
    page.wait_for_selector("#confirm-dialog[open]")
    page.click("#confirm-accept")
    wait_library(page)


def check_rebind_and_dirty_preservation(page, home, message):
    page.fill("#edit-user", "未保存用户")
    page.click("#open-rebind")
    page.wait_for_selector("#rebind-dialog[open]")
    if "不会跟着变" not in page.text_content("#rebind-dialog"):
        raise AssertionError("重新绑定对话框缺少警告")
    page.click("#rebind-cancel")
    page.wait_for_selector("#rebind-dialog", state="hidden")

    rebound = "ab" * 16
    page.click("#open-rebind")
    page.fill("#rebind-message", rebound)
    page.select_option("#rebind-key", "other")
    page.click("#rebind-confirm")
    page.wait_for_function(
        "(message) => document.querySelector('#detail-message').textContent === message",
        arg=rebound,
        timeout=5000,
    )
    if page.input_value("#edit-user") != "未保存用户":
        raise AssertionError("重新绑定覆盖了未保存的元数据")
    if page.is_disabled("#save"):
        raise AssertionError("重新绑定后未保存的元数据应仍可保存")
    if "已重新绑定" not in page.text_content("#save-status"):
        raise AssertionError(page.text_content("#save-status"))

    catalog = json.loads((home / "catalog.json").read_text(encoding="utf-8"))
    if message in catalog["records"] or rebound not in catalog["records"]:
        raise AssertionError("重新绑定没有更新消息索引")
    if catalog["records"][rebound]["key_id"] != "other":
        raise AssertionError("重新绑定没有更新密钥")
    if catalog["records"][rebound]["user"] == "未保存用户":
        raise AssertionError("重新绑定不应保存元数据")

    page.click("#save")
    page.wait_for_function(
        "() => document.querySelector('#save-status').textContent.startsWith('已保存 ')",
        timeout=5000,
    )
    catalog = json.loads((home / "catalog.json").read_text(encoding="utf-8"))
    if catalog["records"][rebound]["user"] != "未保存用户":
        raise AssertionError("重新绑定后的元数据保存失败")
    return rebound


def check_ai_metadata_proposal(page, server, home, message):
    ensure_ai_open(page)
    proposal = {
        "message": message,
        "changes": {"artist": "AI 草案"},
        "new_message": None,
        "new_key_id": None,
        "rebind": False,
    }
    page.evaluate("(proposal) => renderProposal(proposal)", proposal)
    page.wait_for_selector("#ai-proposal-fill")
    page.click("#ai-proposal-fill")
    wait_detail(page)
    page.wait_for_function(
        "() => document.querySelector('#edit-artist').value === 'AI 草案'"
    )
    before = json.loads((home / "catalog.json").read_text(encoding="utf-8"))
    if before["records"][message]["artist"] == "AI 草案":
        raise AssertionError("AI 草案被自动保存")
    if page.is_disabled("#save"):
        raise AssertionError("AI 草案填入后应等待用户保存")
    page.click("#save")
    page.wait_for_function(
        "() => document.querySelector('#save-status').textContent.startsWith('已保存 ')",
        timeout=5000,
    )
    after = json.loads((home / "catalog.json").read_text(encoding="utf-8"))
    if after["records"][message]["artist"] != "AI 草案":
        raise AssertionError("AI 草案保存失败")
    page.click("#back-to-library")
    wait_library(page)


def check_ai_rebind_proposal(page, server, home, message):
    ensure_ai_open(page)
    proposed_message = "cd" * 16
    proposal = {
        "message": message,
        "changes": {},
        "new_message": proposed_message,
        "new_key_id": "studio",
        "rebind": True,
    }
    page.evaluate("(proposal) => renderProposal(proposal)", proposal)
    page.click("#ai-proposal-rebind")
    page.wait_for_selector("#rebind-dialog[open]")
    if page.input_value("#rebind-message") != proposed_message:
        raise AssertionError("AI 重绑定草案没有填入对话框")
    catalog = json.loads((home / "catalog.json").read_text(encoding="utf-8"))
    if proposed_message in catalog["records"]:
        raise AssertionError("AI 重绑定草案被自动执行")
    page.click("#rebind-cancel")
    page.wait_for_selector("#rebind-dialog", state="hidden")
    page.click("#back-to-library")
    wait_library(page)


def ensure_ai_open(page):
    if page.is_hidden("#ai-body"):
        page.click("#ai-toggle")


def check_conflict_reload(page, server, home, message):
    page.fill("#library-search", message)
    wait_total(page, 1)
    open_first_row(page)
    version = int(page.text_content("#detail-version").strip().removeprefix("v"))
    status, body = request(
        server.url,
        "PATCH",
        f"/api/records/{message}",
        {"changes": {"title": "外部修改"}, "version": version},
    )
    if status != 200:
        raise AssertionError(body)
    page.fill("#edit-artist", "冲突本地")
    page.click("#save")
    page.wait_for_function(
        "() => document.querySelector('#save-status').textContent.includes('已在别处更新')"
    )
    if page.is_hidden("#record-conflict-reload"):
        raise AssertionError("冲突后没有载入最新记录的入口")
    page.click("#record-conflict-reload")
    page.wait_for_function(
        "() => document.querySelector('#edit-title').value === '外部修改'"
    )
    if not page.is_hidden("#record-conflict-reload"):
        raise AssertionError("载入最新记录后冲突入口没有隐藏")
    page.click("#back-to-library")
    wait_library(page)
    page.fill("#library-search", "")
    wait_total(page, 1)


def seed_records(server, home):
    for index in range(1, 21):
        title = (
            "一首名字很长很长、用来验证列表标题最多只占两行的测试作品"
            if index == 20
            else "曲"
        )
        server.service.catalog.remember(
            f"{index:032x}",
            f"批量 {index:02d}",
            title,
            "用户",
            "studio",
            str(home / "in.wav"),
            embedded_at=(
                f"2025-12-05T00:00:{index:02d}+08:00"
                if index == 1
                else f"2026-12-05T00:00:{index:02d}+08:00"
            ),
            output=str(home / f"seed-{index:02d}.wav"),
        )


def open_first_row(page):
    page.locator("#records .record-item").first.locator(".record-open").click()
    wait_detail(page)


def wait_detail(page):
    page.wait_for_function(
        """() => {
          return !document.querySelector('#view-record').hidden
            && !document.querySelector('#record-content').hidden;
        }"""
    )


def wait_library(page):
    page.wait_for_function(
        """() => {
          return !document.querySelector('#view-home').hidden
            && document.querySelector('#records').getAttribute('aria-busy') === 'false';
        }"""
    )


def wait_total(page, total):
    page.wait_for_function(
        """(total) => {
          return document.querySelector('#records-total').textContent === `共 ${total} 条`
            && document.querySelector('#records').getAttribute('aria-busy') === 'false';
        }""",
        arg=total,
    )


def request(base, method, path, body):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(base + path, data=data, method=method)
    if body is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request) as response:
            return response.status, json.loads(response.read().decode())
    except urllib.error.HTTPError as error:
        payload = json.loads(error.read().decode())
        error.close()
        return error.code, payload


def parse_color(value):
    text = value.strip().lower()
    if text.startswith("#"):
        digits = text[1:]
        if len(digits) == 3:
            digits = "".join(char * 2 for char in digits)
        if len(digits) == 4:
            digits = "".join(char * 2 for char in digits)
        if len(digits) not in (6, 8):
            raise AssertionError(f"无法解析颜色：{value}")
        channels = [int(digits[index:index + 2], 16) for index in range(0, 6, 2)]
        return tuple(channels)
    match = re.search(r"rgba?\(([^)]+)\)", text)
    if not match:
        raise AssertionError(f"无法解析颜色：{value}")
    channels = [float(part.strip()) for part in match.group(1).split(",")[:3]]
    return tuple(int(round(channel)) for channel in channels)


def contrast_ratio(foreground, background):
    def luminance(color):
        channels = []
        for channel in parse_color(color):
            value = channel / 255
            channels.append(
                value / 12.92
                if value <= 0.03928
                else ((value + 0.055) / 1.055) ** 2.4
            )
        return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]

    first = luminance(foreground)
    second = luminance(background)
    high, low = max(first, second), min(first, second)
    return (high + 0.05) / (low + 0.05)


def assert_contrast(page, foreground, background, pseudo=None, label=""):
    colors = page.evaluate(
        """([foreground, background, pseudo]) => {
          const fg = document.querySelector(foreground);
          const bg = document.querySelector(background);
          if (!fg || !bg) {
            return null;
          }
          return {
            fg: getComputedStyle(fg, pseudo || null).color,
            bg: getComputedStyle(bg).backgroundColor,
          };
        }""",
        [foreground, background, pseudo],
    )
    if not colors:
        raise AssertionError(f"{label} 的元素不存在")
    ratio = contrast_ratio(colors["fg"], colors["bg"])
    if ratio < 4.5:
        raise AssertionError(
            f"{label} 对比度不足：{ratio:.2f}（{colors['fg']} / {colors['bg']}）"
        )


def delay_fetch(page, needle, milliseconds):
    page.evaluate(
        """({needle, milliseconds}) => {
          window.__uiOriginalFetch = window.fetch.bind(window);
          window.__uiFetchUrls = [];
          window.fetch = (...args) => {
            window.__uiFetchUrls.push(String(args[0]));
            return new Promise((resolve, reject) => {
              setTimeout(() => {
                window.__uiOriginalFetch(...args).then(resolve, reject);
              }, milliseconds);
            });
          };
        }""",
        {"needle": needle, "milliseconds": milliseconds},
    )


def restore_fetch(page):
    page.evaluate(
        """() => {
          if (window.__uiOriginalFetch) {
            window.fetch = window.__uiOriginalFetch;
            delete window.__uiOriginalFetch;
          }
        }"""
    )


def fetch_count(page, needle):
    return page.evaluate(
        "(needle) => window.__uiFetchUrls.filter(url => url.includes(needle)).length",
        needle,
    )


def capture(page, name):
    if not SCREENSHOT_DIR:
        return
    target = Path(SCREENSHOT_DIR)
    target.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(target / f"{name}.png"), full_page=True)


if __name__ == "__main__":
    main()
