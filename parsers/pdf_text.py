"""내려받은 PDF 에서 글을 뽑는다. pypdf 나 pdftotext 가 있을 때만 쓴다(필수 의존성이 아니다)."""
import re
import shutil
import subprocess

from .common import ParseError


def drop_running_heads(pages: list[str]) -> list[str]:
    """쪽마다 되풀이되는 머리말·꼬리말을 지운다. 위 두 줄과 아래 한 줄만 보고, 절반 넘는 쪽(적어도 세 쪽)에 같은 줄이 있을 때만이다.

    마지막 선지 뒤에 머리말이 붙는 것을 막는다. 문항·선지·보기로 시작하는 줄과 짧은 줄(이어지는 말일 수 있다)은 남긴다."""
    split = [p.split("\n") for p in pages]
    edges, seen = [], {}
    for n, lines in enumerate(split):
        full = [i for i, x in enumerate(lines) if x.strip()]
        for i in set(full[:2] + full[-1:]):
            key = re.sub(r"\d+", "#", re.sub(r"\s", "", lines[i]))
            if len(key) >= 10 and not re.match(r"\s*(?:[①-⑤]|\d{1,3}\s*[.．)]|문\s*\d|[ㄱ-ㅎ]\s*[.．])", lines[i]):
                edges.append((n, i, key))
                seen.setdefault(key, set()).add(n)
    drop = {(n, i) for n, i, key in edges if len(seen[key]) >= max(3, (len(pages) + 1) // 2)}
    return ["\n".join(x for i, x in enumerate(lines) if (n, i) not in drop) for n, lines in enumerate(split)]


def merge_spacing(layout: str, plain: str) -> str:
    """레이아웃 추출의 줄에 보통 추출에만 있는 빈칸을 더한다. 글자는 레이아웃 것 그대로다.

    양쪽 맞춤 줄은 보통 추출에서 빈칸이 통째로 빠지고, 레이아웃 추출은 드물게 한 칸을 빠뜨린다. 둘 다에 없는 빈칸은 만들지 않는다."""
    chars, spaced = [], set()
    for m in re.finditer(r"(\s*)(\S)", plain):
        if m[1] and "\n" not in m[1]:
            spaced.add(len(chars))
        chars.append(m[2])
    stream, cursor, out = "".join(chars), 0, []
    for line in layout.split("\n"):
        key = re.sub(r"\s", "", line)
        at = stream.find(key, cursor) if key else -1
        if at < 0:
            out.append(line)
            continue
        cursor, k, new, gap = at + len(key), 0, "", True
        for c in line:
            if c.isspace():
                new, gap = new + c, True
                continue
            if not gap and at + k in spaced and c not in ",.?!)]｣」』" and new[-1] not in "([｢「『":
                new += " "
            new, gap, k = new + c, False, k + 1
        out.append(new)
    return "\n".join(out)


def extract(path, *, layout: bool = False) -> str:
    """layout 은 한 단짜리 시험지에만 쓴다. 두 단 시험지는 좌우 줄이 섞인다."""
    try:
        import pypdf
    except ImportError:
        pypdf = None
    if pypdf:
        pages = [p.extract_text() or "" for p in pypdf.PdfReader(str(path)).pages]
        if layout:
            wide = [p.extract_text(extraction_mode="layout") or "" for p in pypdf.PdfReader(str(path)).pages]
            pages = [merge_spacing(w, p) for w, p in zip(wide, pages)]
    elif layout:
        raise ParseError("--layout 은 pypdf 가 있어야 한다")
    elif exe := shutil.which("pdftotext"):
        pages = subprocess.run([exe, "-enc", "UTF-8", str(path), "-"], check=True, capture_output=True, text=True, timeout=120).stdout.split("\f")
    else:
        raise ParseError("PDF 를 읽으려면 pypdf 나 pdftotext 가 있어야 한다. 글을 뽑아 .txt 로 넘겨도 된다")
    body = [p for p in pages if p.strip()]
    if not body or sum(map(len, body)) / len(pages) < 200:
        raise ParseError("글이 거의 없다. 그림으로 된 PDF 로 보인다. 이 도구는 OCR 을 하지 않는다")
    return "\n\f".join(drop_running_heads(pages))
