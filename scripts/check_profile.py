"""离线验证组织主页的产品入口、点子箱及深浅色图片。"""

import re
import struct
import zlib
from html.parser import HTMLParser
from pathlib import Path

PROFILE = Path(__file__).resolve().parents[1] / "profile"
ACCOUNT = "https://github.com/Jonni-java"
PERSONAL_RAW = "https://raw.githubusercontent.com/Jonni-java/Jonni-java/main"
ASSETS = "https://raw.githubusercontent.com/SunCallStudio/.github/main/profile/assets"
IDEA = f"{ACCOUNT}/Jonni-java/issues/new?template=idea.yml"
CARDS = {
    "sunrise": None,
    "gitid": "https://suncall.net/products/git-id-desktop",
    "oigittoolbox": f"{ACCOUNT}/OiGitToolBox",
    "oicamelcase": f"{ACCOUNT}/OiCamelCase",
}
DARK = "(prefers-color-scheme: dark)"
LIGHT = "(prefers-color-scheme: light)"
MOBILE = "(max-width: 600px) and "
IDEA_DARK = f"{PERSONAL_RAW}/assets/ideas/idea-dark.svg"
IDEA_LIGHT = f"{PERSONAL_RAW}/assets/ideas/idea-light.svg"


class ProfileParser(HTMLParser):
    """按链接收集图片来源，保留浏览器匹配 source 的顺序。"""

    def __init__(self):
        """初始化当前链接、图片组及已收集的入口。"""
        super().__init__()
        self.links = []
        self.pictures = {}
        self.link = None
        self.picture = None

    def handle_starttag(self, tag, attrs):
        """读取开始标签及属性，拒绝错位的图片、嵌套入口和空替代文本。"""
        values = dict(attrs)
        if len(values) != len(attrs):
            raise ValueError(f"{tag} 存在重复属性")
        if tag == "a":
            if self.link is not None or self.picture is not None or not values.get("href"):
                raise ValueError("链接缺少 href 或嵌套错误")
            self.link = values["href"]
            self.links.append(self.link)
        elif tag == "picture":
            if self.picture is not None or self.link in self.pictures:
                raise ValueError(f"图片组嵌套或重复：{self.link}")
            self.picture = []
        elif tag in ("source", "img"):
            if self.picture is None:
                raise ValueError(f"{tag} 不在 picture 内")
            if tag == "source":
                if not values.get("media"):
                    raise ValueError("source 缺少媒体条件")
                self.picture.append((values["media"], values.get("srcset")))
            else:
                if not (values.get("alt") or "").strip() or "srcset" in values:
                    raise ValueError("回退图片必须有 alt 且只使用 src")
                self.picture.append((None, values.get("src")))

    def handle_endtag(self, tag):
        """结束当前链接或图片组，错位闭合时抛出 ValueError。"""
        if tag == "picture":
            if self.picture is None:
                raise ValueError("多余的 </picture>")
            self.pictures[self.link] = self.picture
            self.picture = None
        elif tag == "a":
            if self.picture is not None or self.link is None:
                raise ValueError("链接与图片组闭合顺序错误")
            self.link = None


def png_size(path):
    """校验本地 PNG 的块边界及校验和，返回宽高，结构损坏时抛出 ValueError。"""
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 10 * 1024 * 1024:
        raise ValueError(f"图片缺失、为符号链接或超过 10 MiB：{path.name}")
    data = path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"):
        raise ValueError(f"PNG 文件头错误：{path.name}")
    offset = 8
    has_pixels = False
    while offset + 12 <= len(data):
        length, kind = struct.unpack_from(">I4s", data, offset)
        end = offset + 8 + length
        if end + 4 > len(data):
            break
        if zlib.crc32(data[offset + 4:end]) != struct.unpack_from(">I", data, end)[0]:
            raise ValueError(f"PNG 校验和错误：{path.name}")
        offset = end + 4
        if kind == b"IDAT" and length:
            has_pixels = True
        if kind == b"IEND":
            width, height = struct.unpack_from(">II", data, 16)
            if not length and has_pixels and width and height and offset == len(data):
                return width, height
            break
    raise ValueError(f"PNG 图片不完整：{path.name}")


def card_sources(name):
    """按浏览器选择顺序返回指定卡片的媒体条件和公开图片地址。"""
    return [
        (MOBILE + DARK, f"{ASSETS}/{name}-mobile-dark.png"),
        (MOBILE + LIGHT, f"{ASSETS}/{name}-mobile-light.png"),
        (DARK, f"{ASSETS}/{name}-dark.png"),
        (None, f"{ASSETS}/{name}-light.png"),
    ]


def check_card(folder, name, picture):
    """按卡片名称校验媒体条件、图片路径与同尺寸配对，失败抛出 ValueError。"""
    if picture != card_sources(name):
        raise ValueError(f"{name} 的链接、图片地址或媒体条件不匹配")
    for suffix in ("-mobile", ""):
        dark = png_size(folder / f"{name}{suffix}-dark.png")
        light = png_size(folder / f"{name}{suffix}-light.png")
        if dark != light:
            raise ValueError(f"{name}{suffix} 的深浅色尺寸不一致")


def check_profile(markup, folder):
    """读取 README 片段与本地 assets 目录，缺少入口或引用错误时抛出 ValueError。"""
    # 当前主页用 HTML 表达所有入口。混用 Markdown 时先提醒维护者扩展检查，
    # 避免将示例代码当成实际展示，或漏检新链接。
    if re.search(r"^[ \t]*(?:`{3,}|~{3,})|\[[^\[\]\n]*\](?:\(|\[|: )", markup, re.MULTILINE):
        raise ValueError("发现代码围栏或 Markdown 链接，请先核对主页的 HTML 入口")
    parser = ProfileParser()
    parser.feed(markup)
    parser.close()
    if parser.link is not None or parser.picture is not None:
        raise ValueError("链接或图片组未闭合")
    links = [link for link in CARDS.values() if link] + [IDEA, ACCOUNT]
    if sorted(parser.links) != sorted(links):
        raise ValueError("产品、点子箱或作者链接缺失、重复或已变更")
    for name, link in CARDS.items():
        check_card(folder, name, parser.pictures.get(link))
    if parser.pictures.get(IDEA) != [(DARK, IDEA_DARK), (LIGHT, IDEA_LIGHT), (None, IDEA_LIGHT)]:
        raise ValueError("点子箱的深浅色图片或回退图片有误")
    if len(parser.pictures) != len(CARDS) + 1:
        raise ValueError("出现未核对的图片组")


if __name__ == "__main__":
    check_profile((PROFILE / "README.md").read_text(encoding="utf-8"), PROFILE / "assets")
    print("组织主页检查通过")
