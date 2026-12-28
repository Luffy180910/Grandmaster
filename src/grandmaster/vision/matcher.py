"""把 OCR 识别出的文字行匹配成海克斯卡片。

OCR 输出通常有这些噪声：中文字符之间多空格（Windows OCR）、全角半角标点混用、个别字认错、
卡片描述文字和标题混在一起。处理方式：

1. 归一化：NFKC、去空白和标点、转小写。
2. 每行先查精确匹配，再做模糊匹配（rapidfuzz.ratio，没有安装时退回 difflib）。
   太长的行（描述文字）不参与匹配；最佳和次佳过于接近时放弃，避免认错。
3. 未匹配的相邻行尝试两两拼接（名字被拆成两段时）。
4. 三张卡的标题大致在同一水平线上：按纵坐标聚类，取包含不同海克斯最多的一行，按横坐标排序。
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from typing import Callable, Iterable

from grandmaster.geometry import Box

try:
    from rapidfuzz import fuzz, process

    def _ratio(a: str, b: str) -> float:
        return float(fuzz.ratio(a, b))

    def _top2(query: str, choices: list[str]) -> list[tuple[str, float, int]]:
        return [(c, float(s), i) for c, s, i in process.extract(query, choices, scorer=fuzz.ratio, limit=2)]

except ImportError:  # pragma: no cover - rapidfuzz 是依赖，这里只是兜底
    import difflib

    def _ratio(a: str, b: str) -> float:
        return difflib.SequenceMatcher(None, a, b).ratio() * 100.0

    def _top2(query: str, choices: list[str]) -> list[tuple[str, float, int]]:
        scored = sorted(((c, _ratio(query, c), i) for i, c in enumerate(choices)), key=lambda x: x[1], reverse=True)
        return scored[:2]


_STRIP = re.compile(r"[\s\u3000·•・\-—–_~～!！?？,，.。:：;；'\"“”‘’()（）\[\]【】<>《》|/\\+＋*]+")


def normalize(text: str) -> str:
    return _STRIP.sub("", unicodedata.normalize("NFKC", text)).lower()


def bang_count(text: str) -> int:
    """感叹号个数。有的海克斯只差一个「！」（例如「罪恶快感」和「罪恶快感！」）。"""
    return unicodedata.normalize("NFKC", text).count("!")


_ROMAN = re.compile(r"(?<=[\u4e00-\u9fff])\s*[1Il|丨ⅠⅡⅢ](?:\s*[1Il|丨ⅠⅡⅢ])*(?![A-Za-z0-9])")


def tft_key(text: str) -> str:
    """云顶的归一化。「盲盒 I / II / III」只差罗马数字，竖线、小写 l、数字 1 都是它读错的样子，统一成 i。"""
    def fold(m: re.Match) -> str:
        return "".join({"Ⅱ": "ii", "Ⅲ": "iii"}.get(c, "i") for c in m[0] if not c.isspace())

    return normalize(_ROMAN.sub(fold, text))


def tft_family(key: str) -> str:
    return key.rstrip("i")


def tft_marks(text: str) -> int:
    """加号和感叹号的个数：「认知税」和「认知税+」、「成吨的属性」和「成吨的属性！」都是两个海克斯。"""
    return unicodedata.normalize("NFKC", text).count("+") + bang_count(text)


@dataclass(frozen=True)
class OcrLine:
    text: str
    box: Box
    confidence: float = 1.0


def split_words(words: list[tuple[str, Box]], gap_ratio: float = 2.0) -> list[OcrLine]:
    """把 OCR 的一行按字间距拆成几段。

    三张卡的名字在同一高度，Windows OCR 经常把它们识别成一整行（「装甲冲击 高压锅 尖端发明家」），
    整行去匹配就一张都对不上。同一个名字里的字挨得很近，两张卡之间隔得很远，
    间距超过字高的 ``gap_ratio`` 倍就断开。
    """
    words = [(t, b) for t, b in words if t.strip()]
    if not words:
        return []
    words.sort(key=lambda tb: tb[1].x)
    heights = sorted(b.h for _, b in words)
    h = max(heights[len(heights) // 2], 1.0)
    out: list[OcrLine] = []
    seg: list[tuple[str, Box]] = [words[0]]
    for t, b in words[1:]:
        prev = seg[-1][1]
        if b.x - prev.right > h * gap_ratio:
            out.append(_join(seg))
            seg = [(t, b)]
        else:
            seg.append((t, b))
    out.append(_join(seg))
    return out


def _join(seg: list[tuple[str, Box]]) -> OcrLine:
    box = seg[0][1]
    for _, b in seg[1:]:
        box = box.union(b)
    return OcrLine(" ".join(t for t, _ in seg), box)


@dataclass(frozen=True)
class DetectedCard:
    augment_id: int
    name: str
    score: float  # 0~100
    box: Box  # 名字的位置
    text: str
    frame: Box | None = None  # 整张卡的位置


class AugmentMatcher:
    def __init__(self, names: dict[int, str], min_score: float = 72.0, ambiguity_margin: float = 6.0,
                 key: Callable[[str], str] = normalize, marks: Callable[[str], int] = bang_count,
                 family: Callable[[str], str] | None = None) -> None:
        """key：怎么归一化；marks：归一化后同名的几个靠什么分（大乱斗是感叹号，云顶是加号）。

        family：归一化后的名字 → 一族共同的部分。一族里有几个时（「盲盒 I / II / III」），读得不全就不认，免得记错。
        """
        self.key, self.marks = key, marks
        self.min_score = min_score
        self.ambiguity_margin = ambiguity_margin
        self._ids: list[int] = []
        self._norm: list[str] = []
        self._exact: dict[str, list[int]] = {}
        self._bangs: dict[int, int] = {}
        self._names = dict(names)
        for aid, name in names.items():
            n = self.key(name)
            if not n:
                continue
            self._ids.append(int(aid))
            self._norm.append(n)
            self._exact.setdefault(n, []).append(int(aid))
            self._bangs[int(aid)] = self.marks(name)
        self._max_len = max((len(n) for n in self._norm), default=0)
        sizes = Counter(family(n) for n in self._exact) if family else Counter()
        self._exact_only = {n for n in self._exact if family and sizes[family(n)] > 1}

    def _pick(self, ids: list[int], text: str) -> int:
        """归一化后同名的几个海克斯，按记号（感叹号、加号）个数最接近的选。"""
        if len(ids) == 1:
            return ids[0]
        b = self.marks(text)
        return min(ids, key=lambda i: (abs(self._bangs.get(i, 0) - b), i))

    def name_of(self, augment_id: int) -> str:
        return self._names.get(augment_id, str(augment_id))

    # ------------------------------------------------------------------ 单行
    def match_text(self, text: str) -> tuple[int, float] | None:
        n = self.key(text)
        if not n or len(n) > self._max_len + 6:
            return None
        if n in self._exact:  # 精确匹配（包括「邦！」这样的单字名字）
            ids = self._exact[n]
            exact = len(ids) == 1 or any(self._bangs.get(i) == self.marks(text) for i in ids)
            return self._pick(ids, text), 100.0 if exact else 97.0
        if len(n) < 2:
            return None

        # 行里包含完整名字（例如前后多了稀有度、等级等杂字）
        contained = [(len(name), i) for i, name in enumerate(self._norm) if len(name) >= 3 and name in n]
        if contained and len(n) <= max(contained)[0] + 4:
            _, i = max(contained)
            return self._pick(self._exact[self._norm[i]], text), 95.0

        top = _top2(n, self._norm)
        if not top:
            return None
        best_name, best, best_i = top[0]
        if len(best_name) <= 2:  # 两个字的名字只接受精确匹配
            return None
        if best < self.min_score:
            return None
        if len(top) > 1 and top[1][1] > best - self.ambiguity_margin and top[1][0] != best_name:
            return None
        return self._pick(self._exact[best_name], text), best

    # ------------------------------------------------------------------ 一张卡的几次读数
    def exact(self, text: str, repeated: bool = False) -> int | None:
        """一字不差时返回编号。repeated：图里的名字放了两遍。"""
        n = self.key(text)
        bangs = text
        if repeated and len(n) % 2 == 0 and n[: len(n) // 2] == n[len(n) // 2:]:
            n, bangs = n[: len(n) // 2], text[: len(text) // 2 + 1]
        return self._pick(self._exact[n], bangs) if n in self._exact else None

    def combine(self, reads: list[tuple[str, bool]], min_score: float = 60.0, margin: float = 12.0) -> tuple[int, float] | None:
        """几次都没读全时，取和各次读数平均最像的名字；和第二名差得不够多就不认，宁可不认也不认错。"""
        found = [(n, rep) for n, rep in ((self.key(t), rep) for t, rep in reads) if n]
        if not found:
            return None
        scored = sorted(((sum(_ratio(n, name * 2 if rep else name) for n, rep in found) / len(found), name) for name in self._exact),
                        reverse=True)
        (best, name), second = scored[0], scored[1][0] if len(scored) > 1 else 0.0
        if len(name) <= 2 or best < min_score or best - second < margin or name in self._exact_only:
            return None
        return self._pick(self._exact[name], next(t for t, _ in reads if self.key(t))), best

    # ------------------------------------------------------------------ 整屏
    def detect(self, lines: Iterable[OcrLine], max_cards: int = 3) -> list[DetectedCard]:
        lines = [ln for ln in lines if self.key(ln.text)]
        found: list[DetectedCard] = []
        unmatched: list[OcrLine] = []
        for ln in lines:
            m = self.match_text(ln.text)
            if m:
                found.append(DetectedCard(m[0], self.name_of(m[0]), m[1], ln.box, ln.text))
            else:
                unmatched.append(ln)

        # 名字被拆成两段：拼接相邻的未匹配行
        for i, a in enumerate(unmatched):
            for b in unmatched[i + 1 :]:
                if not _adjacent(a.box, b.box):
                    continue
                first, second = (a, b) if (a.box.y, a.box.x) <= (b.box.y, b.box.x) else (b, a)
                m = self.match_text(first.text + second.text)
                if m:
                    found.append(DetectedCard(m[0], self.name_of(m[0]), m[1], a.box.union(b.box), first.text + second.text))

        if not found:
            return []

        # 按纵坐标聚类，取不同海克斯最多的一行
        found.sort(key=lambda c: c.box.cy)
        rows: list[list[DetectedCard]] = []
        for card in found:
            for row in rows:
                ref = row[0].box
                if abs(card.box.cy - ref.cy) <= max(ref.h, card.box.h) * 1.5:
                    row.append(card)
                    break
            else:
                rows.append([card])

        def row_key(row: list[DetectedCard]) -> tuple[int, float]:
            return (len({c.augment_id for c in row}), sum(c.score for c in row))

        best_row = max(rows, key=row_key)
        unique: dict[int, DetectedCard] = {}
        for c in best_row:
            if c.augment_id not in unique or c.score > unique[c.augment_id].score:
                unique[c.augment_id] = c
        cards = sorted(unique.values(), key=lambda c: c.score, reverse=True)[:max_cards]
        return sorted(cards, key=lambda c: c.box.cx)


def _adjacent(a: Box, b: Box) -> bool:
    h = max(a.h, b.h, 1.0)
    same_row = abs(a.cy - b.cy) <= h * 0.6 and min(abs(a.right - b.x), abs(b.right - a.x)) <= h * 2.0
    x_overlap = min(a.right, b.right) - max(a.x, b.x) > -h * 0.5
    stacked = x_overlap and 0 <= max(a.y, b.y) - min(a.bottom, b.bottom) <= h * 0.8
    return same_row or stacked
