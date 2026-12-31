"""组织主页回归测试。所有失败用例都在内存或临时目录内构造。"""

import re
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError

import check_links
from check_profile import ACCOUNT, CARDS, IDEA, PROFILE, check_profile, png_size

README = (PROFILE / "README.md").read_text(encoding="utf-8")
ASSETS = PROFILE / "assets"


class ProfileTests(unittest.TestCase):
    """验证 README 中的入口、图片配对和本地资源。"""

    def test_current_profile(self):
        """当前生产主页必须满足完整的离线检查。"""
        check_profile(README, ASSETS)

    def test_broken_markup(self):
        """错误的入口、主题、顺序或图片说明都必须失败。"""
        for original, replacement in (
            (IDEA, f"{ACCOUNT}/issues"),
            ("idea-dark.svg", "idea-light.svg"),
            ("sunrise-mobile-dark.png", "sunrise-dark.png"),
            ("max-width: 600px", "max-width: 800px"),
            ("</picture>", ""),
            ("gitid-light.png", "GitID-light.png"),
        ):
            with self.subTest(original=original):
                broken = README.replace(original, replacement, 1)
                self.assertNotEqual(README, broken)
                with self.assertRaises(ValueError):
                    check_profile(broken, ASSETS)

    def test_empty_alt(self):
        """验证图片替代文本存在，不约束文案本身。"""
        broken = re.sub(r'alt="[^"]+"', 'alt=" "', README, count=1)
        with self.assertRaisesRegex(ValueError, "alt"):
            check_profile(broken, ASSETS)

    def test_ambiguous_attributes(self):
        """拒绝浏览器与解析器可能给出不同结果的属性和伪回退图。"""
        for broken in (
            README.replace('<a href=', '<a href="https://example.org/" href=', 1),
            README.replace('<img src=', '<source media srcset=', 1),
        ):
            with self.assertRaises(ValueError):
                check_profile(broken, ASSETS)

    def test_markdown_syntax(self):
        """代码块中的图片不能替代真实内容，新增 Markdown 入口也必须被识别。"""
        for broken in (
            f"```html\n{README}\n```",
            f"~~~html\n{README}\n~~~",
            f"{README}\n[另一个入口](https://example.org/)",
            f"{README}\n![图片][logo]\n\n[logo]: https://example.org/logo.png",
        ):
            with self.assertRaises(ValueError):
                check_profile(broken, ASSETS)

    def test_swapped_products(self):
        """即使链接列表没变，卡片也必须指向自己的产品。"""
        first, second = CARDS["oicamelcase"], CARDS["oigittoolbox"]
        broken = README.replace(first, "#swap").replace(second, first).replace("#swap", second)
        with self.assertRaisesRegex(ValueError, "oigittoolbox"):
            check_profile(broken, ASSETS)

    def test_missing_or_corrupt_image(self):
        """拦截不存在的文件、空文件、截断图片与校验和错误。"""
        image = (ASSETS / "sunrise-dark.png").read_bytes()
        with TemporaryDirectory() as temp:
            path = Path(temp) / "test.png"
            with self.assertRaises(ValueError):
                png_size(path)
            for data in (b"", image[:-1], image[:18] + bytes([image[18] ^ 1]) + image[19:]):
                with self.subTest(length=len(data)):
                    path.write_bytes(data)
                    with self.assertRaises(ValueError):
                        png_size(path)

    def test_theme_size_mismatch(self):
        """两张图片都合法时也需检查深浅色切换会不会改变布局。"""
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            for theme, name in (("dark", "sunrise"), ("light", "gitid")):
                source = ASSETS / f"{name}-mobile-{theme}.png"
                (folder / f"sunrise-mobile-{theme}.png").write_bytes(source.read_bytes())
            with self.assertRaisesRegex(ValueError, "尺寸不一致"):
                check_profile(README, folder)


class LinkTests(unittest.TestCase):
    """模拟巡检的网络边界，PR 检查不访问外网。"""

    def test_unknown_target(self):
        """未列入清单的地址在创建网络请求前就必须被拒绝。"""
        with patch.object(check_links, "build_opener") as opener:
            with self.assertRaises(KeyError):
                check_links.probe("https://example.org/")
            opener.assert_not_called()

    def test_wrong_page(self):
        """状态码正常但内容不匹配时，不应把登录页当成目标页面。"""
        with patch.object(check_links, "build_opener") as opener:
            response = opener.return_value.open.return_value.__enter__.return_value
            response.status = 200
            response.headers.get_content_type.return_value = "text/html"
            response.read.return_value = b"<html>Sign in</html>"
            with self.assertRaisesRegex(ValueError, "缺少"):
                check_links.probe(ACCOUNT)

    def test_response_type_and_redirect(self):
        """允许有效的公开响应，拒绝类型错误和跳转到登录页的请求。"""
        with patch.object(check_links, "build_opener") as opener:
            response = opener.return_value.open.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = b"<html>Jonni-java</html>"
            response.headers.get_content_type.return_value = "text/html"
            check_links.probe(ACCOUNT)
            handler = opener.call_args.args[0]
            self.assertIsNone(handler.redirect_request(
                None, None, 302, "Found", {}, "https://github.com/login"
            ))
            response.headers.get_content_type.return_value = "text/plain"
            with self.assertRaisesRegex(ValueError, "响应类型"):
                check_links.probe(ACCOUNT)

    def test_retry_policy(self):
        """对临时故障有限重试，对重定向或地址错误立即报错。"""
        for code, attempts in ((302, 1), (404, 1), (429, 3), (503, 3)):
            with self.subTest(code=code), patch("check_links.time.sleep") as sleep:
                error = HTTPError(ACCOUNT, code, "test", {}, BytesIO())
                with patch.object(check_links, "probe", side_effect=error) as probe:
                    with self.assertRaises(HTTPError):
                        check_links.check_link(ACCOUNT)
                    self.assertEqual(probe.call_count, attempts)
                    self.assertEqual(sleep.call_count, attempts - 1)
                    self.assertTrue(error.closed)

    def test_timeout_recovery(self):
        """第二次请求成功后停止重试。"""
        with patch("check_links.time.sleep"), patch.object(
            check_links, "probe", side_effect=[TimeoutError(), None]
        ) as probe:
            check_links.check_link(ACCOUNT)
            self.assertEqual(probe.call_count, 2)
