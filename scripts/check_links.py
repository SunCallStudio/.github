"""仅从 main 巡检固定的公开入口，不跟随外部重定向，不使用凭据。"""

import time
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from check_profile import ACCOUNT, CARDS, IDEA_DARK, IDEA_LIGHT, PERSONAL_RAW, card_sources

# 新建 Issue 会把匿名用户重定向到登录页，因此直接核验公开模板。
TARGETS = {
    "https://github.com/SunCallStudio": ("text/html", b"git-id-desktop", b"OiCamelCase", b"OiGitToolBox"),
    CARDS["gitid"]: ("text/html", b"git-id-desktop"),
    CARDS["oigittoolbox"]: ("text/html", b"Jonni-java/OiGitToolBox"),
    CARDS["oicamelcase"]: ("text/html", b"Jonni-java/OiCamelCase"),
    ACCOUNT: ("text/html", b"Jonni-java"),
    IDEA_DARK: ("image/svg+xml", b"<svg"),
    IDEA_LIGHT: ("image/svg+xml", b"<svg"),
    f"{PERSONAL_RAW}/.github/ISSUE_TEMPLATE/idea.yml": ("text/plain", b"name:", b"body:"),
    **{
        url: ("image/png", b"\x89PNG\r\n\x1a\n", b"IHDR")
        for name in CARDS
        for _, url in card_sources(name)
    },
}


class NoRedirect(HTTPRedirectHandler):
    """避免将跳转后的登录页或其他站点当作可用入口。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        """拒绝为重定向响应创建下一跳请求，由 urllib 报告原始 HTTP 状态。"""
        return None


def probe(url):
    """检查固定地址的响应类型和内容，非预期页面抛出 ValueError。"""
    content_type, *markers = TARGETS[url]
    request = Request(url, headers={"User-Agent": "SunCallStudio-Profile-Check/1.0"})
    with build_opener(NoRedirect()).open(request, timeout=12) as response:
        body = response.read(1024 * 1024)
        if response.status != 200 or response.headers.get_content_type() != content_type:
            raise ValueError(f"HTTP {response.status} 或响应类型不符")
        if any(marker not in body for marker in markers):
            raise ValueError("缺少预期的页面或资源内容")


def check_link(url):
    """巡检一个公开地址，仅对限流、网络错误和服务器故障重试两次。"""
    for attempt in range(3):
        try:
            probe(url)
            return
        except HTTPError as error:
            error.close()
            if attempt == 2 or (error.code not in (408, 429) and error.code < 500):
                raise
        except (OSError, HTTPException):
            if attempt == 2:
                raise
        time.sleep(2 ** attempt)


def main():
    """依次核验所有入口，列出故障地址，有失败时返回非零退出码。"""
    failed = 0
    for url in TARGETS:
        try:
            check_link(url)
            print(f"通过 {url}")
        except (OSError, HTTPException, ValueError) as error:
            failed += 1
            print(f"失败 {url}（{error}）")
    return int(failed > 0)


if __name__ == "__main__":
    raise SystemExit(main())
