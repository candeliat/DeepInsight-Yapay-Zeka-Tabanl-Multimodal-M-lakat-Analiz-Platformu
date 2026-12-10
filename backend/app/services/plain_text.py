"""
Model çıktısındaki kalın yazı işaretlerini (**metin**) temizler.

Mülakat soruları düz metin gösterilir ve sesli okunur; prompt istemese de model bazen önemli
kısmı ** ile sarıyor. Python'daki `**kwargs`, `f(**a)`, `2 ** 3` gibi kullanımlar korunur:
yalnızca açılışı ve kapanışı olan, aynı satırdaki işaretler silinir.
"""
from typing import AsyncIterator, Tuple

# Akışta kapanışı beklenen metnin üst sınırı; aşılırsa işaret olduğu gibi geçer.
_MAX_HELD = 600


def _is_word(ch: str) -> bool:
    return ch.isalnum() or ch == "_"


def _consume(buf: str, prev: str, final: bool) -> Tuple[str, str, str]:
    """(gönderilebilecek metin, bekletilen metin, son işlenen karakter). `final`: devamı gelmeyecek."""
    out = []
    while buf:
        i = buf.find("**")
        if i < 0:
            keep = 1 if buf.endswith("*") and not final else 0
            cut = len(buf) - keep
            out.append(buf[:cut])
            return "".join(out), buf[cut:], buf[cut - 1] if cut else prev
        if i:
            out.append(buf[:i])
            prev, buf = buf[i - 1], buf[i:]
        if len(buf) < 3 and not final:
            return "".join(out), buf, prev

        opens = len(buf) > 2 and not (_is_word(prev) or prev in ("*", "`")) and not buf[2].isspace() and buf[2] != "*"
        end = buf.find("**", 2) if opens else -1
        newline = buf.find("\n", 2) if opens else -1
        if opens and newline >= 0 and (end < 0 or newline < end):
            opens = False
        if opens and end < 0:
            if not final and len(buf) < _MAX_HELD:
                return "".join(out), buf, prev
            opens = False
        if opens:
            if len(buf) == end + 2 and not final:
                return "".join(out), buf, prev  # kapanıştan sonraki karakter henüz gelmedi
            after = buf[end + 2:end + 3]
            if not buf[end - 1].isspace() and not (after and (_is_word(after) or after == "*")):
                out.append(buf[2:end])
                prev, buf = buf[end - 1], buf[end + 2:]
                continue
        out.append("**")
        prev, buf = "*", buf[2:]
    return "".join(out), "", prev


def strip_bold(text: str) -> str:
    return _consume(text, "", final=True)[0]


async def strip_bold_stream(deltas: AsyncIterator[str]) -> AsyncIterator[str]:
    """Parça parça gelen metinde aynı temizlik; işaret parçalar arasında bölünmüş olabilir."""
    held, prev = "", ""
    async for delta in deltas:
        out, held, prev = _consume(held + delta, prev, final=False)
        if out:
            yield out
    out, _, _ = _consume(held, prev, final=True)
    if out:
        yield out
